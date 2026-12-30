#!/usr/bin/env python3
"""Context budget gate: hand off before a session's context outgrows its model's budget.

Context = input_tokens + cache_read_input_tokens + cache_creation_input_tokens +
output_tokens of the newest main-chain (non-sidechain) assistant record with a numeric
`message.usage` counter, read backward from the tail of `transcript_path` and stopping at
a `compact_boundary` system record (/compact). Records whose model starts with `<`
(`<synthetic>`: harness-written, all-zero usage) are skipped. The model is that record's
`message.model`; BUDGETS maps it to a trigger and a ceiling. The count lags one model
call: tool results written since that record are not in it yet.

  * UserPromptSubmit: at or past the trigger, inject a short handoff warning.
  * PostToolUse: inject the same warning when the context first crosses the trigger (even
    straight past the ceiling) or, below the ceiling, crosses a new WARN_STEP boundary
    since the previous assistant message; at most once per assistant message id (a
    per-session state file), so parallel calls of one message warn once.
  * PreToolUse: at or past the ceiling, deny every tool except the handoff set (see
    handoff_allowed).

Never fires inside a subagent: its hook payload carries the PARENT's transcript_path
(delegation-gate.py, Rule 3), so its own count is not readable there. A non-empty
`agent_id` (set only inside a subagent) or a transcript in a `subagents/` directory
(projects/<project>/<session>/subagents/agent-<id>.jsonl) exempts the call.
`agent_type` alone does not: a main session started with a settings agent carries it.
A T3 `delegate_task` child is its own session with its own transcript, so it is measured
like any main session.

Off switch: CLAUDE_CONTEXT_BUDGET_GATE=off. A missing or unreadable transcript, or one
with no usage record yet, is a silent no-op. At the ceiling, an error while deciding
whether a PreToolUse call is a handoff call denies it, and the deny reason names the
error. Any other internal error after the payload parsed prints
`context-budget-gate: internal error, gate inactive: ...` and exits 1 (non-blocking: the
call proceeds and the user sees it).
"""
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import time
import urllib.parse

GATE = "context-budget-gate"
OFF_ENV = "CLAUDE_CONTEXT_BUDGET_GATE"
# Extra directories the handoff may write at the ceiling (os.pathsep-separated, `~` ok),
# such as a notes vault's session folder.
WRITE_DIRS_ENV = "CLAUDE_CONTEXT_BUDGET_WRITE_DIRS"
# Scripts the handoff may run at the ceiling as `python3 -I <exact path> <args>`
# (os.pathsep-separated absolute paths, `~` ok), such as a notes vault's hub writer.
SCRIPTS_ENV = "CLAUDE_CONTEXT_BUDGET_SCRIPTS"

# (model-id substring, trigger, ceiling); the first match wins. Substrings, so gateway
# and Bedrock prefixes still match.
BUDGETS = (
    ("haiku-5", 100_000, 100_000),  # Haiku 5.5 bills 5x above 100K: no overrun band
    ("4-5", 130_000, 130_000),      # the 4.5 models have 200K windows
)
DEFAULT_BUDGET = (200_000, 300_000)  # 1M-window models, and an unknown model
WARN_STEP = 10_000
USAGE_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
              "output_tokens")
SCAN_CHUNK_BYTES = 65536

READ_TOOLS = frozenset(("Read", "Grep", "Glob", "ToolSearch", "TodoWrite",
                        "AskUserQuestion", "Skill"))
T3_PREFIX = "mcp__t3-code__"
T3_TOOLS = frozenset(("t3_thread_launch", "t3_thread_update", "t3_thread_configure",
                      "t3_thread_organize", "t3_thread_read", "t3_thread_send",
                      "t3_thread_list", "t3_thread_wait", "send_to_user",
                      "task_status", "task_cancel"))
WRITE_TOOLS = frozenset(("Write", "Edit", "MultiEdit"))
# No stash: it rewrites work-tree files, and a config entry can be a symlink to one.
GIT_SUBCOMMANDS = frozenset(("status", "diff", "log", "add", "commit", "push"))
# Long options that write files, run programs or force a push. git accepts any unique
# prefix of a long option, so a word that abbreviates one of these is rejected too.
GIT_DENIED_LONG = ("output", "exec", "upload-pack", "receive-pack", "config-env",
                   "force", "force-with-lease")
# Push options that delete or overwrite refs, name or shift the destination, or push
# to other repos' remotes too (prefixes rejected the same way).
GIT_PUSH_DENIED_LONG = ("mirror", "delete", "prune", "repo", "recurse-submodules", "push-option")
# Environment that moves git's repo, index, objects or config away from what the cwd shows.
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
           "GIT_OBJECT_DIRECTORY", "GIT_CONFIG", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
           "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS")
# A push repository argument, and a remote name in config: a plain name, never a path.
RE_REMOTE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
# A T3 thread id for `t3-delete-thread <id>`: never an option, never a path.
RE_THREAD_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.%-]*$")
# The only characters a Bash command may hold outside single quotes (besides the space
# that separates words), with shell_words()' rules for `=` and `~`. bash (default
# options, or extglob, failglob, nocaseglob, dotglob) and zsh (default options,
# or EXTENDED_GLOB, KSH_GLOB, MAGIC_EQUAL_SUBST and the other glob options the tests list)
# pass each word on as written. `^` is left out: under EXTENDED_GLOB `^zz` globs to every
# file name in the directory.
UNQUOTED_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                           "0123456789_@%+=:,./~-")
# Every git word but a commit message keeps to the option, ref and path alphabet.
RE_GIT_WORD = re.compile(r"^[\w@%+=:,./~^-]+$")
RE_MESSAGE_FLAG = re.compile(r"^(-[A-Za-z]*m|--message)$")
# Repo config that can put the work tree somewhere else: core.worktree, or an include
# that could set it, anywhere on a line (`[core] worktree = x` is one line).
RE_GIT_CONFIG_MOVES = re.compile(r"worktree\s*=|\[\s*include", re.I)
# A HEAD git accepts (validate_headref): a symbolic ref into refs/, or an object id.
RE_GIT_HEAD = re.compile(r"ref:\s*refs/|[0-9a-fA-F]{40}")
# Complete config lines accepted for push, after trimming spaces and tabs.
RE_CONFIG_SKIP = re.compile(r"(?:[#;].*)?")
RE_CONFIG_SECTION = re.compile(r'\[([A-Za-z0-9-]+)(?:[ \t]+"([^"\\]*)"|\.([A-Za-z0-9.-]+))?\]')
RE_CONFIG_KEY = re.compile(r"([A-Za-z][A-Za-z0-9-]*)(?:[ \t]*=[ \t]*([A-Za-z0-9@%+=:,./~^*_-]*))?")
# A simple value can still redirect a push, supply a refspec or run a program.
# Accept only clone settings, identity, pull preferences and tool metadata.
# Ignore subsections here, but retain them for remote lookup in _push_allowed.
GIT_PUSH_CONFIG_KEYS = frozenset((
    "core.repositoryformatversion", "core.filemode", "core.bare", "core.logallrefupdates",
    "core.ignorecase", "core.precomposeunicode", "core.symlinks",
    "remote.url", "remote.fetch", "remote.gh-resolved",
    "branch.remote", "branch.merge", "branch.rebase", "branch.gh-merge-base",
    "branch.t3-merge-base", "branch.t3-merge-base-ref", "branch.vscode-merge-base",
    "user.name", "user.email",
))
# File names the handoff may write at the ceiling: no git metadata name ends this way.
HANDOFF_SUFFIXES = (".md", ".json")
RE_SESSION = re.compile(r"^[\w.-]{1,128}$")  # same as read-budget-gate.py
STATE_MAX_AGE = 7 * 86400

# T3CODE_THREAD_ID prefix of a T3 `delegate_task` child (read-budget-gate.py, the same).
T3_DELEGATE_CHILD_PREFIX = "thread:delegated-task:"
HANDOFF = {
    "t3-thread": ("write the handoff and resume memory, then t3_thread_launch the "
                  "continuation"),
    "t3-child": "put the handoff in your final reply to the parent and stop",
    "terminal": ("write the handoff file, then tell the user to start a new session "
                 "from it"),
}
SESSION_NAMES = {"t3-thread": "a T3 thread", "t3-child": "a T3 delegate_task child",
                 "terminal": "a terminal session with no T3 tools"}

_PARSED = False


def budget(model):
    for needle, trigger, ceiling in BUDGETS:
        if needle in model:
            return trigger, ceiling
    return DEFAULT_BUDGET


def session_kind():
    tid = os.environ.get("T3CODE_THREAD_ID", "")
    if tid.startswith(T3_DELEGATE_CHILD_PREFIX):
        return "t3-child"
    return "t3-thread" if tid else "terminal"


def _lines_backward(path):
    """Complete lines of `path`, newest first, read backward in chunks. The chunks of a
    line longer than one chunk are joined once, so a huge record scans in linear time."""
    with open(path, "rb") as fh:
        pos = fh.seek(0, os.SEEK_END)
        pending = []  # chunks of the oldest, still incomplete line, newest chunk first
        while pos > 0:
            step = min(SCAN_CHUNK_BYTES, pos)
            pos -= step
            fh.seek(pos)
            parts = fh.read(step).split(b"\n")
            pending.append(parts[-1])
            if len(parts) == 1:
                continue
            lines = [b"".join(reversed(pending))] + parts[-2:0:-1]
            pending = [parts[0]]
            for line in lines:
                if line.strip():
                    yield line
        line = b"".join(reversed(pending))
        if line.strip():
            yield line


def _shallow(text, keep):
    """`text` (JSON) with every array or object nested deeper than `keep` levels replaced
    by null, scanned without recursion."""
    out, depth, in_str, esc = [], 0, False, False
    for c in text:
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "[{":
            depth += 1
            if depth == keep + 1:
                out.append("null")
        elif c in "]}":
            depth -= 1
            if depth == keep:
                continue
        if depth <= keep:
            out.append(c)
    return "".join(out)


def _loads(text, keep):
    """json.loads(text). Model-shaped JSON (a tool_use input, in a transcript record or a
    hook payload) can nest past the json module's recursion limit, which would raise
    RecursionError; then only the outer `keep` levels are read, deeper values as null."""
    try:
        return json.loads(text)
    except RecursionError:
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        return json.loads(_shallow(text, keep))


def recent_usage(path, want):
    """[(context, model)] for the newest `want` distinct main-chain assistant messages
    with usage, newest first. A message streamed as several records (one message.id) is
    counted once, from its newest record."""
    out, seen = [], set()
    for raw in _lines_backward(path):
        boundary = b'"compact_boundary"' in raw
        if not boundary and (b'"usage"' not in raw or b'"assistant"' not in raw):
            continue
        try:
            rec = _loads(raw, 3)  # record, message, usage: the counters are at level 3
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("isSidechain"):
            continue
        if rec.get("type") == "system" and rec.get("subtype") == "compact_boundary":
            break  # /compact: older records are not in the context any more
        if rec.get("type") != "assistant":
            continue
        msg = rec.get("message")
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(usage, dict):
            continue
        model = msg.get("model") if isinstance(msg.get("model"), str) else ""
        if model.startswith("<"):
            continue
        counts = [v for v in (usage.get(k) for k in USAGE_KEYS)
                  if isinstance(v, int) and not isinstance(v, bool)]
        if not counts:
            continue  # `usage: {}` or no numeric counter: not a measurement
        mid = msg.get("id")
        if mid is not None and mid in seen:
            continue
        seen.add(mid)
        out.append((sum(counts), model, mid))
        if len(out) >= want:
            break
    return out


def is_subagent_transcript(path):
    """A subagent's own transcript: projects/<project>/<session>/subagents/<id>.jsonl."""
    return os.path.basename(os.path.dirname(path)) == "subagents"


def over_ceiling(transcript):
    """True when this gate is on and the session at `transcript` is at or past its
    model's ceiling. read-budget-gate.py calls it so the handoff's reads are not denied."""
    if os.environ.get(OFF_ENV, "").lower() == "off" or not isinstance(transcript, str) \
            or not transcript or is_subagent_transcript(transcript):
        return False
    try:
        usages = recent_usage(transcript, 1)
    except OSError:
        return False
    return bool(usages) and usages[0][0] >= budget(usages[0][1])[1]


def _load_coordinator_gate():
    """coordinator-gate.py's crew-config reader, so the handoffs dir and its validation
    cannot drift. Its main() is guarded by __name__, so exec is inert."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coordinator-gate.py")
    spec = importlib.util.spec_from_file_location("coordinator_gate", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _same(a, b):
    """`a` and `b` are one file: compared by identity when both exist, so a case variant
    (APFS is case-insensitive) or a symlinked spelling matches, else by resolved path."""
    try:
        return os.path.samestat(os.stat(a), os.stat(b))
    except OSError:
        return os.path.realpath(a) == os.path.realpath(b)


def _below(path, root):
    """The components of `path`, symlinks resolved, below `root` ([] for `root` itself),
    or None when it is neither. Each ancestor of the resolved path is compared with
    `root` by _same, so a part that does not exist yet still counts."""
    parts = os.path.realpath(path).split(os.sep)
    for i in range(len(parts), 0, -1):
        if _same(os.sep.join(parts[:i]) or os.sep, root):
            return parts[i:]
    return None


def _config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def _fs_path(p):
    """`p` is a str the OS takes as a path: os.fsencode encodes it (no lone surrogate)
    and it holds no NUL. Anything else makes os.stat and realpath raise."""
    try:
        return isinstance(p, str) and b"\0" not in os.fsencode(p)
    except UnicodeError:
        return False


def _memory_dirs(path):
    """Each `<config>/projects/<project>/memory` dir that `path`, as written or with
    symlinks resolved, is or lies in, by its name alone. `<config>` is an existing dir,
    $CLAUDE_CONFIG_DIR or a `.claude*` dir of $HOME, matched by _same, so no write creates
    a new `.claude*` entry; the other names match case-insensitively. Writes go only to
    the ones _contained accepts."""
    out = []
    for p in {os.path.normpath(path), os.path.realpath(path)}:
        parts = p.split(os.sep)
        for i in range(3, len(parts)):
            if parts[i].casefold() == "memory" and parts[i - 2].casefold() == "projects":
                base = os.sep.join(parts[:i - 2]) or os.sep
                if not os.path.isdir(base):
                    continue
                if (os.path.basename(base).casefold().startswith(".claude")
                        and _same(os.path.dirname(base), os.path.expanduser("~"))) \
                        or _same(base, _config_dir()):
                    out.append(os.sep.join(parts[:i + 1]))
    return out


def _hidden(path):
    return any(p.startswith(".") for p in path.split(os.sep))


def _config_entries():
    """The config dir and every `.claude*` entry of $HOME (~/.claude-personal,
    ~/.claude.json, a case variant): what no write may reach."""
    home = os.path.expanduser("~")
    try:
        names = [n for n in os.listdir(home) if n.casefold().startswith(".claude")]
    except OSError:
        names = []
    return [_config_dir()] + [os.path.join(home, n) for n in names]


def _is_memory_slot(parts):
    return len(parts) == 3 and parts[0].casefold() == "projects" and \
        parts[2].casefold() == "memory"


def _contained(root, memory=False):
    """`root` may take handoff writes: an absolute path that, with symlinks resolved, is,
    holds and lies in no config entry (_config_entries, by identity through _below) and
    has no component starting with `.`, as given or resolved. A memory dir's own
    `<config>` (from _memory_dirs) is a config entry too, even before it exists. A memory
    dir is checked resolved only, and may lie in a config entry at its own place,
    projects/<project>/memory, where the hidden check does not apply."""
    if not os.path.isabs(root):
        return False
    entries = _config_entries()
    if memory:
        entries.append(os.path.dirname(os.path.dirname(os.path.dirname(root))))
    if any(_below(c, root) is not None for c in entries):
        return False
    homes = [b for b in (_below(root, c) for c in entries) if b is not None]
    if homes:
        return memory and all(_is_memory_slot(b) for b in homes)
    return (memory or not _hidden(os.path.normpath(root))) and \
        not _hidden(os.path.realpath(root))


def _write_roots():
    """The handoffs, delivery and WRITE_DIRS_ENV dirs that _contained accepts."""
    cg = _load_coordinator_gate()
    roots = [cg.load_layout()["handoffs_dir"]]
    try:
        with open(cg._crew_config_file(), "r") as fh:
            delivery = json.load(fh).get("delivery_dir")
    except Exception:
        delivery = None
    delivery = cg._valid_layout_value(delivery)
    if delivery:
        roots.append(delivery)
    for d in os.environ.get(WRITE_DIRS_ENV, "").split(os.pathsep):
        d = d.strip()
        if d:
            roots.append(cg._expand_tilde(d))
    return [r for r in roots if _contained(r)]


def _write_allowed(file_path):
    """A handoff-shaped file (HANDOFF_SUFFIXES) in a memory dir or a write root that
    _contained accepts, with no hidden component below that root once symlinks are
    resolved and no `.git` component anywhere, as written or resolved, so no git metadata
    (HEAD, config, objects/, refs/, a .git file or dir) can be planted and no symlink
    leads out of the root. A `..` component is refused: the OS applies it after the
    symlink before it, where normpath would drop both. An existing file must be a regular
    file with one link, so it is no hard link to a config file."""
    if not file_path or not _fs_path(file_path):
        return False
    raw = os.path.expanduser(file_path)
    if not os.path.isabs(raw) or os.pardir in raw.split(os.sep):
        return False
    path = os.path.normpath(raw)
    real = os.path.realpath(path)
    if not (path.endswith(HANDOFF_SUFFIXES) and real.endswith(HANDOFF_SUFFIXES)) or \
            any(p.lower() == ".git" for p in path.split(os.sep) + real.split(os.sep)):
        return False
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            return False
    except FileNotFoundError:
        pass
    except OSError:
        return False
    memory = [m for m in _memory_dirs(path) if _contained(m, memory=True)]
    for root in memory + _write_roots():
        below = _below(path, root)
        if below and not any(p.startswith(".") for p in below):
            return True
    return False


def _in_write_root(path):
    """`path` is or lies in a memory dir, even one _contained refuses, or a write root
    (by _below, so also through a symlink or a case variant): a place the handoff may
    write, so git must not run there."""
    return any(_below(path, r) is not None for r in _memory_dirs(path) + _write_roots())


def _touches_config(path):
    """`path`, symlinks resolved, is in or holds a config entry (_config_entries)."""
    return any(_below(path, c) is not None or _below(c, path) is not None
               for c in _config_entries())


def _git_file(path, *, newline=None):
    """The text of a git metadata file: "" when it does not exist, None when it is not a
    regular file of at most 1 MiB (a FIFO would block the hook) or cannot be read."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return ""
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > 1 << 20:
        return None
    try:
        with open(path, "r", errors="replace", newline=newline) as fh:
            return fh.read()
    except OSError:
        return None


def _has_legacy_remotes(gitdir):
    """Git can take a push destination from these files instead of repo config."""
    for name in ("remotes", "branches"):
        try:
            with os.scandir(os.path.join(gitdir, name)) as entries:
                if next(entries, None) is not None:
                    return True
        except FileNotFoundError:
            continue
        except OSError:
            return True  # cannot rule out a legacy remote
    return False


def _push_metadata_safe(gitdir):
    """Keep push metadata inside its git dir, itself checked by _touches_config.
    Git can update config (-u) and append to hard-linked reflogs in place.
    Local clones share object files by hard link. Git installs objects by
    link or rename, so only the symlink containment check applies there."""
    def hard_linked(st):
        return stat.S_ISREG(st.st_mode) and st.st_nlink > 1

    for name in ("config", "config.worktree", "commondir", "HEAD", "packed-refs",
                 "objects", "shallow", "remotes", "branches", "refs", "logs"):
        path = os.path.join(gitdir, name)
        if os.path.islink(path) and _below(path, gitdir) is None:
            return False
        try:
            st = os.stat(path)
            if name != "objects" and hard_linked(st):
                return False
        except FileNotFoundError:
            continue
        except OSError:
            return False
    pending = [(os.path.join(gitdir, name), name == "objects")
               for name in ("refs", "logs", "objects")]
    seen = set()
    while pending:
        path, in_objects = pending.pop()
        real = os.path.realpath(path)
        # An internal symlink can also expose an object directory via refs or logs.
        if (real, in_objects) in seen:
            continue
        seen.add((real, in_objects))
        try:
            with os.scandir(real) as entries:
                for entry in entries:
                    if entry.is_symlink() and _below(entry.path, gitdir) is None:
                        return False
                    try:
                        st = entry.stat()
                    except FileNotFoundError:
                        continue  # a dangling internal link must not skip its siblings
                    if not in_objects and hard_linked(st):
                        return False
                    if stat.S_ISDIR(st.st_mode):
                        pending.append((entry.path, in_objects))
        except FileNotFoundError:
            continue  # e.g. no reflogs yet
        except OSError:
            return False
    # Alternate object stores are outside the scope of this walk.
    return not any(os.path.lexists(os.path.join(gitdir, "objects", "info", name))
                   for name in ("alternates", "http-alternates"))


def _repo_configs(d, push=False):
    """The config texts (`config`, `config.worktree`) of the repo git finds from `d`, [] for
    none, or None when git run in `d` could read or change a config entry: `d` touches
    one (_touches_config), or so does that repo, the nearest dir at or above `d` that holds
    `.git` (its work tree, the git dir a `gitdir:` file names, and that git dir's
    commondir) or is a git dir itself. A repo config that could move the work tree
    elsewhere (core.worktree, an include), git metadata that cannot be read as a plain
    file, or a git dir git would not take (no valid HEAD, objects/ or refs/: git would
    walk past it to a repo above) counts as reaching config too. For push, also refuse
    legacy remote files and metadata links that escape the git dir."""
    p = os.path.realpath(d)
    texts = []
    paths = [p]
    while True:
        dotgit = os.path.join(p, ".git")
        gitdir = None
        if os.path.lexists(dotgit):
            gitdir = dotgit
            if not os.path.isdir(dotgit):
                if push and _touches_config(dotgit):
                    return None
                text = _git_file(dotgit)
                if text is None:
                    return None
                first = text.split("\n", 1)[0]
                if first.startswith("gitdir:"):
                    gitdir = os.path.join(p, first[len("gitdir:"):].strip())
            paths.append(p)
        elif all(os.path.lexists(os.path.join(p, n)) for n in ("HEAD", "objects", "refs")):
            gitdir = p
        if gitdir is not None:
            common = _git_file(os.path.join(gitdir, "commondir"))
            if common is None:
                return None
            gitdirs = [gitdir] + ([os.path.join(gitdir, common.strip())]
                                  if common.strip() else [])
            if any(_touches_config(g) for g in gitdirs):
                return None
            if push and any(not _push_metadata_safe(g) or _has_legacy_remotes(g)
                            for g in gitdirs):
                return None
            head = _git_file(os.path.join(gitdir, "HEAD"))
            if not (head and RE_GIT_HEAD.match(head)) or not all(
                    os.path.isdir(os.path.join(gitdirs[-1], n)) for n in ("objects", "refs")):
                return None
            for text in (_git_file(os.path.join(g, n), newline="")
                         for g in gitdirs for n in ("config", "config.worktree")):
                if text is None or RE_GIT_CONFIG_MOVES.search(text):
                    return None
                texts.append(text)
            break
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return None if any(_touches_config(x) for x in paths) else texts


def _config_values(texts):
    """{(section, subsection, key): [value, ...]} of git config texts, section and key
    lowercased, or None if any line or key falls outside the subset accepted for push.
    A key without an equals sign has value None."""
    out = {}
    for text in texts:
        # Only LF ends a git config comment. Other splitlines() separators can
        # make a commented-out section look active and hide a pushurl.
        text = text.replace("\r\n", "\n")
        if re.search(r"[\x00\r\v\f\x1c-\x1e\x85\u2028\u2029]", text):
            return None
        sec = None
        for line in text.removeprefix("\ufeff").split("\n"):  # git skips one leading BOM
            if (len(line) - len(line.rstrip("\\"))) % 2:
                return None
            line = line.strip(" \t")
            if RE_CONFIG_SKIP.fullmatch(line):
                continue
            m = RE_CONFIG_SECTION.fullmatch(line)
            if m:
                name, sub, old_sub = m.groups()
                sec = (name.lower(), old_sub.lower() if old_sub else sub)
                continue
            m = RE_CONFIG_KEY.fullmatch(line)
            if not m or sec is None:
                return None
            key = m.group(1).lower()
            if f"{sec[0]}.{key}" not in GIT_PUSH_CONFIG_KEYS:
                return None
            out.setdefault(sec + (key,), []).append(m.group(2))
    return out


def _push_url_allowed(url):
    """A push URL that leads to no config entry or write root: a network URL (a scheme
    other than file://, or scp-like `host:path`), or a local path, absolute or `~/`, or a
    file:// URL, where neither the path nor the `<path>.git` git also tries reaches config
    (_repo_configs) or is in a write root. A relative path is denied: git resolves it
    from a dir this hook does not know."""
    if url is None:
        return False
    m = re.match(r"([A-Za-z0-9+.-]+)://", url)
    if m and m.group(1).lower() != "file":
        return True
    if m:
        path = urllib.parse.unquote(url[m.end():])
        path = path[path.find("/"):] if "/" in path else ""  # drops a host part
    elif ":" in url.split("/", 1)[0]:
        return True
    else:
        path = os.path.expanduser(url)
    if not os.path.isabs(path) or not _fs_path(path):
        return False
    return not any(_in_write_root(p) or _repo_configs(p, push=True) is None
                   for p in (path, path + ".git"))


def _push_allowed(args, configs):
    """`git push <args>` sends only where _push_url_allowed lets it, read from the repo's
    `configs`: the repository argument is a plain remote name (RE_REMOTE_NAME) or absent.
    Checked are the named remote's pushurl and url values (the name itself when it has no
    url: git then takes it as a path), or with no argument every remote that
    remote.pushDefault, branch.*.remote or branch.*.pushRemote names (`.` is this repo)
    and origin; and every `url.<base>` that insteadOf or pushInsteadOf rewrites to. A push
    that recurses into submodules by config, or a `--` word, is denied."""
    if "--" in args:
        return False
    cfg = _config_values(configs)
    if cfg is None:
        return False
    for key in (("push", None, "recursesubmodules"), ("submodule", None, "recurse")):
        if any(v is None or v.lower() not in ("false", "no", "off", "0", "check")
               for v in cfg.get(key, ())):
            return False
    positional = [w for w in args if not w.startswith("-")]
    # An empty source or a null object ID deletes the destination. Reject all
    # hex-only sources, regardless of object format or abbreviation length.
    if any(re.fullmatch(r"[0-9a-fA-F]*", spec.partition(":")[0]) for spec in positional[1:]):
        return False
    if positional:
        if not RE_REMOTE_NAME.match(positional[0]):
            return False
        names = positional[:1]
    else:
        names = [v for (sec, sub, key), vals in cfg.items() for v in vals
                 if (sec, sub, key) == ("remote", None, "pushdefault")
                 or (sec == "branch" and key in ("remote", "pushremote"))]
        if ("remote", "origin", "url") in cfg or ("remote", "origin", "pushurl") in cfg:
            names.append("origin")
    urls = [sub for (sec, sub, key) in cfg
            if sec == "url" and key in ("insteadof", "pushinsteadof")]
    for name in names:
        if name == ".":
            continue
        if name is None or not RE_REMOTE_NAME.match(name):
            urls.append(name)  # a URL or path in branch.*.remote
            continue
        own = cfg.get(("remote", name, "url"), [])
        urls += cfg.get(("remote", name, "pushurl"), []) + (own or [name])
    return all(_push_url_allowed(u) for u in urls)


def _allowed_script(word):
    """`word` is, exactly, the normalized absolute path of a script listed in SCRIPTS_ENV."""
    if not os.path.isabs(word) or os.path.normpath(word) != word:
        return False
    for s in os.environ.get(SCRIPTS_ENV, "").split(os.pathsep):
        s = os.path.expanduser(s.strip())
        if s and os.path.isabs(s) and os.path.normpath(s) == word:
            return True
    return False


def _git_arg_denied(word, push):
    """An argument that writes a file, runs a program, sets config, or on push forces,
    deletes, mirrors or prunes remote refs, also as an attached value (`--message=--output=X`,
    `-m=--output=X`)."""
    if word.startswith("--"):
        name, _, value = word[2:].partition("=")
        denied = GIT_DENIED_LONG + (GIT_PUSH_DENIED_LONG if push else ())
        if name and any(f.startswith(name) for f in denied):
            return True
        return value.startswith("-") and _git_arg_denied(value, push)
    if word.startswith("-") and len(word) > 1:
        flags = word[1:]
        if "c" in flags or (push and any(f in flags for f in "fdo")):
            return True
        return "--" in flags and _git_arg_denied(flags[flags.index("--"):], push)
    return push and word.startswith(("+", ":"))  # +<refspec> forces, :<ref> deletes


def _git_words_denied(words, message_ok):
    """A word that is not plain (RE_GIT_WORD), or a denied argument. With `message_ok`,
    the word after -m/--message, or a --message= word, is free text that must not itself
    be a denied argument."""
    push = words[0] == "push"
    message_next = False
    for w in words[1:]:
        if message_next or (message_ok and w.startswith("--message=")):
            message_next = False
            if _git_arg_denied(w, push):
                return True
            continue
        if not RE_GIT_WORD.match(w) or _git_arg_denied(w, push):
            return True
        message_next = message_ok and bool(RE_MESSAGE_FLAG.match(w))
    return False


def shell_words(cmd):
    """The words of `cmd` if bash, zsh (with the options UNQUOTED_CHARS names) and POSIX
    shlex all read it the same way, else None.

    Outside single quotes only UNQUOTED_CHARS and the space between words may appear. A
    single-quoted span is literal in all three and may hold anything but a control
    character. Refused too: `''` (zsh's RC_QUOTES reads it as a quote character), a word
    that starts with `=` (zsh expands `=cmd` to a path), an unquoted `=` after `=` or `:`
    (MAGIC_EQUAL_SUBST expands `a==cmd` the same way), and an unquoted `~` that bash or
    zsh would expand other than as `~` or `~/...` at a word start, which becomes $HOME
    here as it does in the shell."""
    if not isinstance(cmd, str) or "''" in cmd:
        return None
    words, word, i = [], None, 0
    while i < len(cmd):
        c = cmd[i]
        if c == " ":
            if word is not None:
                words.append("".join(word))
                word = None
            i += 1
            continue
        if word is None:
            word = []
            if c == "=":
                return None
            if c == "~":
                if cmd[i + 1:i + 2] not in ("", "/", " "):
                    return None  # ~user, ~+, ~-, ~1, ~'x'
                word.append(os.path.expanduser("~"))
                i += 1
                continue
        if c == "'":
            end = cmd.find("'", i + 1)
            if end < 0:
                return None
            span = cmd[i + 1:end]
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in span):
                return None
            word.append(span)
            i = end + 1
            continue
        if c not in UNQUOTED_CHARS or (c in "~=" and cmd[i - 1] in "=:"):
            return None  # `~` and `=` after `=` or `:` expand in an assignment-shaped word
        word.append(c)
        i += 1
    if word is not None:
        words.append("".join(word))
    return words


def _bash_allowed(cmd, cwd):
    """`:` alone, or ONE simple command whose words shell_words() reads: git
    status/diff/log/add/commit/push (optionally `git -C <dir> ...`), run outside
    every memory dir and write root and where it cannot reach a config entry
    (_repo_configs), with no GIT_ENV variable set, no file-writing, program-running,
    config or remote-ref-overwriting argument (_git_words_denied), and a push only to a
    destination _push_allowed accepts; or `python3 -I <script listed in SCRIPTS_ENV>
    <args>`; or `<dir>/t3-delete-thread <one thread id>`, so a handoff continuation
    can still delete its predecessor (thread-lineage-gate.py) at the ceiling."""
    words = shell_words(cmd)
    if not words:
        return False
    if words == [":"]:
        return True
    if len(words) == 2 and os.path.basename(words[0]) == "t3-delete-thread":
        return bool(RE_THREAD_ID.match(words[1])) and not _in_write_root(words[0])
    if len(words) >= 3 and words[:2] == ["python3", "-I"]:
        return _allowed_script(words[2])
    if words[0] != "git" or not _fs_path(cwd) or any(v in os.environ for v in GIT_ENV):
        return False
    rest, gitdir = words[1:], ""
    if len(rest) >= 2 and rest[0] == "-C":
        if not RE_GIT_WORD.match(rest[1]):
            return False
        gitdir, rest = rest[1], rest[2:]
    if not rest or rest[0] not in GIT_SUBCOMMANDS:
        return False
    # A memory dir or write root can hold files the handoff wrote: git there could read
    # planted repo metadata (core.fsmonitor runs a program), and a shell glob there could
    # turn a planted file name into a git option. So neither the payload cwd nor the -C
    # dir (an absolute -C drops the cwd from the join) may be in one.
    # Nor may git run where it could read or change a config entry (_repo_configs), and a
    # push goes only where _push_allowed lets it.
    gitcwd = os.path.join(cwd, gitdir)
    if _in_write_root(cwd) or _in_write_root(gitcwd):
        return False
    configs = _repo_configs(gitcwd, push=rest[0] == "push")
    if configs is None or _git_words_denied(rest, message_ok=rest[0] == "commit"):
        return False
    return rest[0] != "push" or _push_allowed(rest[1:], configs)


def handoff_allowed(tool, tool_input, cwd):
    if tool in READ_TOOLS:
        return True
    if isinstance(tool, str) and tool.startswith(T3_PREFIX):
        return tool[len(T3_PREFIX):] in T3_TOOLS
    if tool in WRITE_TOOLS:
        return _write_allowed(tool_input.get("file_path"))
    if tool == "Bash":
        return _bash_allowed(tool_input.get("command"), cwd)
    return False


def warning(ctx, model, trigger, ceiling):
    text = (f"{GATE}: context {ctx:,} tokens, at or past the {trigger:,} trigger for "
            f"{model or 'an unknown model'}. Finish the current pass only; start no new "
            f"pass, PR or fix round. Then {HANDOFF[session_kind()]}.")
    if ctx >= ceiling:
        text += f" The {ceiling:,} ceiling is reached: only handoff tools run."
    return text


def deny_reason(ctx, model, ceiling):
    kind = session_kind()
    paths = " ".join(f"In {SESSION_NAMES[k]}: {HANDOFF[k]}."
                     for k in sorted(HANDOFF, key=lambda k: k != kind))
    return (f"BLOCKED by {GATE}: context {ctx:,} tokens is at or past the {ceiling:,} "
            f"ceiling for {model or 'an unknown model'}. Only handoff tools run now: "
            f"Read/Grep/Glob/Skill, .md/.json memory and handoff writes, git status/diff/"
            f"log/add/commit/push outside those dirs and config, scripts listed in "
            f"{SCRIPTS_ENV}, `t3-delete-thread <id>`, and T3 thread tools. "
            f"Hand off now; this looks like {SESSION_NAMES[kind]}. {paths} "
            f"Off switch: relaunch with {OFF_ENV}=off.")


def _first_warning_for(payload, transcript, mid):
    """True once per assistant message id per session: records `mid` in a per-session
    state file (the read-budget-gate.py ledger layout), flock-serialized so parallel
    calls of one message race safely. A message without an id, or a state file that
    cannot be used, always warns."""
    if mid is None:
        return True
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    base = os.path.join(config_dir, "state", "context-budget")
    sid = payload.get("session_id")
    if not isinstance(sid, str) or not RE_SESSION.match(sid):
        sid = "t-" + hashlib.sha256(transcript.encode()).hexdigest()[:32]
    try:
        os.makedirs(base, exist_ok=True)
        fd = os.open(os.path.join(base, sid + ".json"), os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                last = json.loads(fh.read() or "{}").get("warned")
            except (ValueError, AttributeError):
                last = None
            if last == mid:
                return False
            fh.seek(0)
            fh.truncate()
            json.dump({"warned": mid}, fh)
    except OSError:
        return True
    _prune_state(base)
    return True


def _prune_state(base):
    """Remove state files untouched for STATE_MAX_AGE; errors are ignored."""
    cutoff = time.time() - STATE_MAX_AGE
    try:
        with os.scandir(base) as entries:
            for e in entries:
                try:
                    if e.is_file(follow_symlinks=False) and \
                            e.stat(follow_symlinks=False).st_mtime < cutoff:
                        os.unlink(e.path)
                except OSError:
                    pass
    except OSError:
        pass


def emit_context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event,
                                             "additionalContext": text}}))
    sys.exit(0)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))
    sys.exit(0)


def main():
    if os.environ.get(OFF_ENV, "").lower() == "off":
        sys.exit(0)
    try:
        payload = _loads(sys.stdin.read(), 1)  # a too-deep tool_input reads as null
    except Exception:
        sys.exit(0)
    if not isinstance(payload, dict):
        sys.exit(0)
    global _PARSED
    _PARSED = True

    transcript = payload.get("transcript_path")
    agent_id = payload.get("agent_id")
    if isinstance(agent_id, str) and agent_id:
        sys.exit(0)  # subagent: only the parent's transcript is visible here
    if not isinstance(transcript, str) or not transcript:
        sys.exit(0)
    if is_subagent_transcript(transcript):
        sys.exit(0)

    event = payload.get("hook_event_name")
    want = 2 if event == "PostToolUse" else 1
    try:
        usages = recent_usage(transcript, want)
    except OSError:
        sys.exit(0)  # missing or unreadable transcript
    if not usages:
        sys.exit(0)
    ctx, model, mid = usages[0]
    trigger, ceiling = budget(model)
    if ctx < trigger:
        sys.exit(0)

    if event == "UserPromptSubmit":
        emit_context(event, warning(ctx, model, trigger, ceiling))
    if event == "PostToolUse":
        prev = usages[1][0] if len(usages) > 1 else None
        crossed = prev is None or prev < trigger or budget(usages[1][1]) != (trigger, ceiling)
        if (crossed or (ctx < ceiling and prev // WARN_STEP < ctx // WARN_STEP)) \
                and _first_warning_for(payload, transcript, mid):
            emit_context(event, warning(ctx, model, trigger, ceiling))
        sys.exit(0)
    if event == "PreToolUse" and ctx >= ceiling:
        reason = deny_reason(ctx, model, ceiling)
        try:
            tool = payload.get("tool_name")
            tool_input = payload.get("tool_input")
            cwd = payload.get("cwd")
            if not isinstance(cwd, str) or not os.path.isabs(cwd):
                cwd = os.getcwd()
            allowed = handoff_allowed(tool, tool_input if isinstance(tool_input, dict)
                                      else {}, cwd)
        except Exception as exc:  # not proven a handoff call, so it does not run
            deny(f"{reason} {GATE}: internal error, call denied: "
                 f"{type(exc).__name__}: {exc}")
        if allowed:
            sys.exit(0)
        deny(reason)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # fail open, surfaced once the payload parsed
        if _PARSED:
            try:
                print(f"{GATE}: internal error, gate inactive: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
            except BaseException:
                pass
            sys.exit(1)
        sys.exit(0)
