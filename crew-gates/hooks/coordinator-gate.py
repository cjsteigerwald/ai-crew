#!/usr/bin/env python3
"""PreToolUse gate on Edit|MultiEdit|Write|NotebookEdit|Read|Grep|Glob|Bash: keep a
coordinator session out of repo content.

A main session that has loaded the `coordinate-threads` skill is a COORDINATOR. Its
context test (SKILL.md, Role): if an action would bring repo content, logs or command
output into the coordinator, or change a repo, a worker does it instead. This gate
enforces the mechanical part of that rule.

Active only when the transcript contains `coordinate-threads` at all (a byte precheck,
before any JSON parsing) and its main chain (sidechain records skipped) holds EITHER
  - an assistant tool_use named "Skill" whose input.skill is `coordinate-threads` or ends
    with `:coordinate-threads`, AND a later tool_result for that id that is not is_error
    (no id or no result yet: not active). The input key was confirmed against 186 local
    Skill tool_uses: always `skill`, optional `args`; OR
  - a GENUINE user message (see _genuine_user_text) that opens with the slash-command
    wrapper and names `/coordinate-threads` or `/<plugin>:coordinate-threads`. Two
    wrapper shapes occur in real transcripts: `<command-name>/x</command-name>...` and,
    for skill commands, `<command-message>x</command-message>\\n<command-name>/x...`.

Workspace layout comes from the crew config (see Layout below). With the defaults:
  WORK = ~/repos/work, HOME = ~/repos/work/home (NAME = its basename, `home`),
  HANDOFFS = ~/repos/work/handoffs, T3 = ~/.t3/worktrees.

Rules when active (paths: `~` expanded, relative against payload cwd, realpath'd):
  HOME WORKTREE  <dirname HOME>/NAME-*/** and T3/NAME/**.
  ALLOWED_WRITE  <config>/projects/*/memory/** and <config>/plans/** (config = ~/.claude
                 and $CLAUDE_CONFIG_DIR), HANDOFFS/**, home worktrees (NOT the primary
                 HOME), /tmp/**, /private/tmp/**, $TMPDIR/**, and /dev/** (2>/dev/null).
  REPO           WORK/** except HOME, home worktrees and HANDOFFS; T3/** except
                 T3/NAME/**; and the two container dirs themselves.
  Edit/MultiEdit/Write/NotebookEdit  deny unless ALLOWED_WRITE.
  Read                     deny when file_path is REPO.
  Grep/Glob                deny when the search root (path or cwd; for Glob, the static
                           prefix of the pattern resolved against that root) is REPO or
                           an ANCESTOR of a repo root (~, ~/repos, ~/.t3 ...): they recurse.
  Bash (best effort)       see _bash_reason, _segment_reason, _git_reason, _gh_reason.
  PRIMARY HOME   the primary HOME clone is readable, and not writable by file tools or
                 shell writes. Its git commands are limited to PRIMARY_HOME_GIT: reads,
                 fetch, ls-remote, pull --ff-only, worktree add/remove (no --force)/list/
                 prune, branch -d/-D and listing, branch deletes by push, and merge
                 --ff-only. Anything else (checkout, switch, reset, commit, stash,
                 update-ref, a merge or pull without --ff-only, a git alias ...) is denied
                 there, and so is any option that makes an allowed command write a file or
                 run a program: -c (also attached, -c<name>=<value>), --config-env,
                 --exec-path=, --upload-pack, --receive-pack, --exec, -u and
                 --update-head-ok (fetch/pull/ls-remote), --output, --output-directory,
                 --ext-diff, --textconv. git accepts a unique prefix of a long option
                 (`--upload-pa=` runs as --upload-pack), so any `--` name of 3 or more
                 characters that is a unique prefix of one of them is denied too (`--text`, a full
                 option of its own, excepted).
                 The primary home counts as targeted when the -C dir, the --git-dir or the
                 --work-tree resolves there (relative ones against the -C dir, as git
                 does). Home worktrees keep the worktree rules.
  GIT_* ENV      a git call carrying a GIT_*= assignment (`GIT_DIR=x git ...`,
                 `env GIT_DIR=x git ...`), or `export`/`declare`/`typeset` of a GIT_*
                 variable, is denied wherever it points: a coordinator never needs one.
  gh pr create -R  allowed only when the value names the same host/owner/repo as the
                 HOME clone's `origin` (a hostless owner/repo means $GH_HOST, else
                 github.com). That origin is read with `git remote get-url` (local, 2 s
                 timeout, inherited GIT_DIR-style variables removed); when it cannot be read
                 or parsed, the call is DENIED -- the one fail-closed rule, since a
                 coordinator never opens a PR elsewhere. When the same command line sets
                 GH_HOST or GH_REPO (`GH_HOST=x gh ...`, `env GH_REPO=x gh ...`, or an
                 earlier assignment or export), a hostless -R is denied (the gate cannot
                 know the host gh will use), and so is `gh pr create` with GH_REPO and no -R.

Layout: keys workspace_root, coordinator_home, handoffs_dir and t3_worktrees_dir of the
crew config file, resolved like lib/crew-config.sh: $CREW_CONFIG_FILE, else
${CLAUDE_CONFIG_DIR:-~/.claude}/plugins/data/crew/config.json. A leading `~` expands to
$HOME. A missing file, malformed JSON, or an invalid value uses that key's default
(crew-gates convention: the gates never crash on config). See _valid_layout_value; the
same rule is in crew-configure `set` and the skills' step 0.

Override: a line of its own reading `coordinator: solo` in the LATEST genuine user
message allows everything until the next genuine user message. Quoting it mid-sentence
(as the deny message does) does not count. Off switch: CLAUDE_COORDINATOR_GATE=off.

Design rules, same priority as delegation-gate.py:
  1. FAIL OPEN on any internal error (sole exception: `gh pr create -R` with an unreadable
     home origin, above). Unparseable payload, non-object tool_input, or no
     transcript: silent allow (with no transcript the skill cannot have been loaded).
     Sibling load failure or any exception after the payload parsed: exit 1 with
     `coordinator-gate: internal error` on stderr -- a non-blocking error, so the call
     proceeds and the user sees it.
  2. NEVER fire inside a subagent: the subagent IS the worker.
  3. Cheap when it does not matter: the tool call is classified first, and the
     transcript is read only when the call would be denied.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys

GATE = "coordinator-gate"
SKILL = "coordinate-threads"
TOOLS_WRITE = frozenset(("Edit", "Write", "NotebookEdit", "MultiEdit"))
TOOLS_READ = frozenset(("Read", "Grep", "Glob"))

_HERE = os.path.dirname(os.path.abspath(__file__))
# Sibling gates ship in this plugin's hooks/ directory. The env override exists for the
# test suite only (to prove a load failure fails open).
DG_PATH = os.environ.get("CLAUDE_COORDINATOR_GATE_DG_PATH") or os.path.join(
    _HERE, "delegation-gate.py")
RB_PATH = os.environ.get("CLAUDE_COORDINATOR_GATE_RB_PATH") or os.path.join(
    _HERE, "read-budget-gate.py")

# Workspace layout keys of the crew config, with their defaults (same as
# lib/crew-config.sh).
LAYOUT_DEFAULTS = {
    "workspace_root": "~/repos/work",
    "coordinator_home": "~/repos/work/home",
    "handoffs_dir": "~/repos/work/handoffs",
    "t3_worktrees_dir": "~/.t3/worktrees",
}

RE_OVERRIDE = re.compile(r"^\s*coordinator:\s*solo\s*$", re.I | re.M)
# A leading `<command-message>...</command-message>` precedes `<command-name>` in skill
# slash commands; read-budget-gate's RE_COMMAND_NAME is anchored on `<command-name>` and
# so is applied after stripping it.
RE_COMMAND_MESSAGE = re.compile(r"^\s*<command-message>[^<>]*</command-message>\s*")
RE_COMMAND_NAME_VALUE = re.compile(r"<command-name>\s*([^<>\s]+)\s*</command-name>")
# Record flags that mark a user-typed record as NOT a genuine user message.
NOT_GENUINE_FLAGS = ("isMeta", "isCompactSummary", "isVisibleInTranscriptOnly",
                     "isSidechain")
# T3 Code writes its automatic wake-ups as user records with promptSource "sdk" and
# string content -- the same markers as a typed message -- so they are told apart by the
# first non-blank line. Found by surveying promptSource "sdk" records in local T3
# transcripts (2026-11-17). "[SYSTEM NOTIFICATION" was seen only in api-request-blob
# records, and is listed in case it ever reaches a user record.
T3_WAKE_PREFIXES = (
    "Delegated task node:delegated-task:",     # delegate_task completion report
    "Update on pull request #",                # PR watch notice
    "Context handoff (full_thread_summary):",  # provider context handoff
    "[SYSTEM NOTIFICATION",                    # background-task event
)

CONTENT_READERS = frozenset((
    "cat", "head", "tail", "less", "more", "sed", "gsed", "awk", "gawk", "grep", "egrep",
    "fgrep", "rg", "find", "wc", "jq", "yq", "diff", "cmp", "tree", "sort", "uniq", "cut",
    "nl", "bat", "xxd", "od", "strings"))
# Readers that, given no path operand, read the CURRENT DIRECTORY rather than stdin.
# grep is one only with -r/-R; rg only as the first stage of a pipeline.
CWD_READERS = frozenset(("find", "tree"))
# Readers that recurse: an operand (or cwd) that is an ancestor of a repo root reads it.
RECURSIVE = frozenset(("find", "tree", "rg"))
# Flags that take the NEXT word as their value, beyond read-budget-gate's VALUE_FLAGS.
EXTRA_VALUE_FLAGS = {
    "cut": ("-d", "-f", "-c", "-b", "--delimiter", "--fields", "--characters", "--bytes"),
    "sort": ("-k", "-t", "-o", "-S", "-T", "--key", "--field-separator", "--output"),
    "uniq": ("-f", "-s", "-w", "--skip-fields", "--skip-chars", "--check-chars"),
    "nl": ("-b", "-n", "-s", "-v", "-w", "-i"),
    "od": ("-A", "-t", "-N", "-j", "-w"),
    "xxd": ("-c", "-g", "-l", "-s", "-o"),
    "strings": ("-n", "-t", "-e"),
    "diff": ("-U", "-C", "-x", "-X", "--label"),
    "tree": ("-L", "-P", "-I", "-o"),
    "yq": ("-f", "--from-file", "-I", "--indent", "-o", "--output-format"),
    "bat": ("-l", "-r", "-H", "--language", "--line-range", "--highlight-line"),
}
# Flags whose value names a file the reader opens (cut's -f is a field list, not one).
FILE_VALUE_FLAGS = {
    "grep": ("-f", "--file"), "egrep": ("-f", "--file"), "fgrep": ("-f", "--file"),
    "rg": ("-f", "--file"), "sed": ("-f", "--file"), "awk": ("-f",),
    "jq": ("-f", "--from-file"), "yq": ("-f", "--from-file"),
    "diff": ("-X", "--exclude-from"),
}
FIRST_IS_SCRIPT = frozenset(("grep", "egrep", "fgrep", "rg", "sed", "gsed", "awk", "gawk",
                             "jq", "yq"))
ALIASES = {"gsed": "sed", "gawk": "awk"}

CLOUD_CLIS = frozenset(("kubectl", "az", "terraform", "tofu", "helm", "kubelogin"))
GIT_CONTENT = frozenset(("show", "diff", "blame", "grep", "cat-file", "ls-files",
                         "ls-tree"))
# `--exec-path` takes a value only as `--exec-path=<dir>`; bare, it prints the path.
GIT_OPTS_WITH_VALUE = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace",
                                 "--super-prefix", "--config-env"))
# Options that make an allowed command write a file or run a program: denied in the
# primary home on any subcommand (name before any `=`), and so is any unique-prefix
# abbreviation of one (_bad_long_opt). -u/--update-head-ok are checked per subcommand.
# `git grep -O` is checked by _grep_pager_opt. `-o` is not listed: it is read-only for ls-files and grep, and push's -o only passes
# a string to the server.
PRIMARY_HOME_BAD_OPTS = frozenset(("--upload-pack", "--receive-pack", "--exec", "--output",
                                   "--output-directory", "--ext-diff", "--textconv",
                                   "--open-files-in-pager"))
UPLOAD_PACK_U = frozenset(("fetch", "pull", "ls-remote"))
# Full options of their own that happen to begin a bad option's name.
PREFIX_OK = frozenset(("--text",))
GH_ENV = ("GH_HOST", "GH_REPO")
RE_GIT_ENV = re.compile(r"^GIT_\w*=")
EXPORTERS = frozenset(("export", "declare", "typeset", "local", "readonly"))
# Commands that change files: denied when a TARGET is REPO. For cp and ln only the
# destination is a target (the source is left untouched).
FILE_MUTATORS = frozenset(("rm", "mv", "cp", "mkdir", "rmdir", "touch", "chmod", "chown",
                           "ln", "truncate"))
DEST_ONLY = frozenset(("cp", "ln"))
# Git subcommands that change a checkout: denied when the effective dir is REPO (or
# unknown) or a path operand is REPO. commit and push are stricter (home worktrees only);
# branch, config, worktree, pull and merge carry exceptions, see _git_reason.
GIT_MUTATORS = frozenset(("checkout", "switch", "restore", "reset", "pull", "merge",
                          "rebase", "cherry-pick", "revert", "stash", "apply", "am",
                          "clean", "rm", "mv", "add", "tag"))
# Git subcommands allowed in the PRIMARY home clone, which a coordinator reads, prepares
# worktrees from and cleans up, but never changes the checkout of. An allow list, so an
# unknown subcommand or a git alias is denied there. pull, merge, worktree, branch, push
# and config pass this list and are then narrowed by _git_reason (--ff-only only; no
# forced or admin worktree actions; branch deletes and listing; push deletes; config
# reads). remote and reflog are limited to PRIMARY_HOME_ACTIONS.
PRIMARY_HOME_GIT = frozenset((
    "status", "log", "show", "diff", "blame", "grep", "cat-file", "ls-files", "ls-tree",
    "rev-parse", "rev-list", "merge-base", "show-ref", "for-each-ref", "describe",
    "name-rev", "shortlog", "whatchanged", "show-branch", "cherry", "range-diff",
    "count-objects", "check-ignore", "check-attr", "check-ref-format", "verify-commit",
    "verify-tag", "var", "version", "help", "config", "remote", "reflog", "ls-remote",
    "fetch", "pull", "merge", "worktree", "branch", "push"))
# First positional allowed for these in the primary home (None: no positional).
PRIMARY_HOME_ACTIONS = {"remote": (None, "get-url", "show"),
                        "reflog": (None, "show", "exists")}
BRANCH_READONLY = frozenset(("--list", "-l", "-a", "-r", "-v", "-vv", "--all", "--remotes",
                             "--verbose", "--show-current"))
# Read-only branch filters; each may take the NEXT word as its value (a commit, a format,
# a sort key), which is then not a new branch name.
BRANCH_FILTERS = frozenset(("--merged", "--no-merged", "--contains", "--no-contains",
                            "--format", "--points-at", "--sort"))
# git config options that write; without one, `git config <key>` reads.
CONFIG_WRITES = frozenset(("--unset", "--unset-all", "--add", "--replace-all",
                           "--rename-section", "--remove-section", "-e", "--edit"))
GH_API_CONTENT = ("/logs", "/zipball", "/tarball")

_PARSED = False


def allow(reason=""):
    if reason and os.environ.get("COORDINATOR_GATE_DEBUG"):
        print(f"[{GATE}] allow: {reason}", file=sys.stderr)
    sys.exit(0)


READ_TOOLS = ("Read", "Grep", "Glob")


def deny(what, tool=None):
    if tool in READ_TOOLS:
        route = ("Send the lookup to a read-only Agent lane: claude-crew:claude-scout to "
                 "find things, claude-crew:claude-reader to digest them")
    else:
        route = ("Send a lookup or digest to a read-only Agent lane (claude-crew:claude-scout "
                 "/ claude-crew:claude-reader); hand edits and other work to a worker "
                 "(delegate_task or t3_thread_launch)")
    reason = (f"{GATE}: this session is a coordinator ({SKILL} is loaded). {what}. "
              f"{route}. The user can lift "
              "this for one turn by sending a line \"coordinator: solo\", or for the "
              "session with CLAUDE_COORDINATOR_GATE=off.")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    sys.exit(0)


def internal_error(detail):
    print(f"{GATE}: internal error, gate inactive: {detail}", file=sys.stderr)
    sys.exit(1)  # non-blocking error: the call proceeds, the user sees it


def _load_sibling(name, path):
    """Load a crew gate as a module. Each guards main() by __name__, so exec is inert."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- Path classes -----------------------------------------------------------------------


def _real(p):
    return os.path.realpath(os.path.expanduser(p))


def _under(p, root):
    return p == root or p.startswith(root.rstrip(os.sep) + os.sep)


WRITE_AREAS = "memory, plans, handoffs, home worktrees, tmp"


def _crew_config_file():
    """Path of the crew config file, resolved like lib/crew-config.sh (an empty variable
    counts as unset there too)."""
    if os.environ.get("CREW_CONFIG_FILE"):
        return os.environ["CREW_CONFIG_FILE"]
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude")
    return os.path.join(base, "plugins", "data", "crew", "config.json")


def _expand_tilde(v):
    """Leading `~` or `~/` to $HOME, as lib/crew-config.sh does (`~user` is left alone)."""
    if v == "~" or v.startswith("~/"):
        return os.path.expanduser("~") + v[1:]
    return v


def _valid_layout_value(v):
    """The expanded path for a raw config value, or None when it is invalid. Checked on the
    RAW value, before any trimming: a string; no leading or trailing whitespace. Then
    trailing `/`s are removed and the rest must start with `/` or `~/` and end in a name,
    not `.` or `..` (so `/abs/path/` is valid, while `/`, `//`, `/.`, `/tmp/..`, `~/` and
    `~/.` are invalid); and its normpath, then realpath, is not `/`. crew-configure `set`
    applies the same rule."""
    if not isinstance(v, str) or not v or v != v.strip():
        return None
    v = v.rstrip("/")
    if not (v.startswith("/") or v.startswith("~/")):
        return None
    if v.rsplit("/", 1)[-1] in ("", ".", ".."):
        return None
    e = _expand_tilde(v)
    n = os.path.normpath(e)
    if not os.path.isabs(e) or n == "/" or not os.path.basename(n):
        return None
    try:
        if os.path.realpath(n) == "/":
            return None
    except Exception:
        return None
    return e


def load_layout():
    """{key: absolute path} for LAYOUT_DEFAULTS' keys. Never raises: any problem with the
    file or a value falls back to that key's default."""
    data = {}
    try:
        with open(_crew_config_file(), "r") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        pass
    out = {}
    for key, default in LAYOUT_DEFAULTS.items():
        out[key] = _valid_layout_value(data.get(key)) or _expand_tilde(default)
    return out


class Paths:
    def __init__(self):
        home = os.path.expanduser("~")
        layout = load_layout()
        self.work = _real(layout["workspace_root"])
        self.t3 = _real(layout["t3_worktrees_dir"])
        # The coordinator's own repo: its primary clone is readable but not writable (its
        # git commands are limited to PRIMARY_HOME_GIT), and its worktrees
        # (<parent>/<name>-*) are the coordinator's to change. The name and
        # parent come from the configured path, not its realpath, so a symlinked home keeps
        # the name the user configured. Candidates are realpaths, so the parent is matched
        # in both its configured and canonical forms.
        configured = layout["coordinator_home"].rstrip(os.sep)
        self.home = _real(configured)
        self.home_name = os.path.basename(configured)
        parent = os.path.dirname(configured)
        self.home_parents = {parent, _real(parent)}
        # T3 worktrees of the home repo are home worktrees, like <parent>/<name>-*.
        self.t3_home = os.path.join(self.t3, self.home_name)
        self.handoffs = _real(layout["handoffs_dir"])
        bases = [os.path.join(home, ".claude")]
        if os.environ.get("CLAUDE_CONFIG_DIR"):
            bases.append(os.environ["CLAUDE_CONFIG_DIR"])
        self.configs = {_real(b) for b in bases if os.path.isabs(os.path.expanduser(b))}
        tmps = ["/tmp", "/private/tmp"]
        if os.path.isabs(os.environ.get("TMPDIR") or ""):
            tmps.append(os.environ["TMPDIR"])
        self.tmps = {_real(t) for t in tmps} | {"/tmp", "/private/tmp"}

    def resolve(self, p, cwd):
        """Absolute realpath of p, or None when it cannot be known (a variable, a command
        substitution, a quoted-span placeholder, `~user`, or relative with no cwd)."""
        if not isinstance(p, str):
            return None
        p = p.strip().strip("'\"")
        if not p:
            return None
        for var in ("${HOME}", "$HOME"):
            if p == var or p.startswith(var + "/"):
                p = "~" + p[len(var):]
        if p.startswith("~"):
            if p != "~" and not p.startswith("~/"):
                return None
            p = os.path.expanduser(p)
        if "$" in p or "`" in p:
            return None
        if not p.startswith("/"):
            if not (isinstance(cwd, str) and cwd.startswith("/")):
                return None
            p = os.path.join(cwd, p)
        return os.path.realpath(p)

    def primary_home(self, p):
        return bool(p) and _under(p, self.home)

    def home_worktree(self, p):
        # The primary home is never one of its worktrees, even when its target's name
        # happens to match <name>-*.
        if not p or _under(p, self.home):
            return False
        if _under(p, self.t3_home):
            return True
        for parent in self.home_parents:
            if _under(p, parent) and p != parent:
                first = os.path.relpath(p, parent).split(os.sep)[0]
                if first.startswith(self.home_name + "-"):
                    return True
        return False

    def allowed_write(self, p):
        if not p:
            return False
        if _under(p, "/dev"):
            return True
        if any(_under(p, t) for t in self.tmps):
            return True
        if _under(p, self.handoffs) or self.home_worktree(p):
            return True
        for base in self.configs:
            if _under(p, base) and p != base:
                parts = os.path.relpath(p, base).split(os.sep)
                if parts[0] == "plans":
                    return True
                if len(parts) >= 3 and parts[0] == "projects" and parts[2] == "memory":
                    return True
        return False

    def repo(self, p):
        if not p:
            return False
        if _under(p, self.t3):
            return not _under(p, self.t3_home)
        if not _under(p, self.work):
            return False
        if p == self.work:
            return True
        return not (_under(p, self.home) or _under(p, self.handoffs)
                    or self.home_worktree(p))

    def covers_repo(self, p):
        """p is REPO or an ancestor of a repo root, so a recursive walk from p reads one."""
        return bool(p) and (self.repo(p) or _under(self.work, p) or _under(self.t3, p))

    def write_reason(self, label, p):
        if self.repo(p):
            return f"{label} would change a repo"
        return f"{label} is outside the coordinator's write areas ({WRITE_AREAS})"


# --- Tool classification ----------------------------------------------------------------


def _static_root(pattern):
    """Directory prefix of an absolute glob pattern before its first wildcard."""
    m = re.search(r"[*?\[{]", pattern)
    if m is None:
        return pattern
    return pattern[:m.start()].rsplit("/", 1)[0] or "/"


def _file_reason(tool, inp, cwd, paths):
    """Deny reason for a file tool, or None."""
    if tool in TOOLS_WRITE:
        target = inp.get("file_path") or inp.get("notebook_path")
        p = paths.resolve(target, cwd)
        if not paths.allowed_write(p):
            return paths.write_reason(f"{tool} of {target or '<no path>'}", p)
        return None
    if tool == "Read":
        t = inp.get("file_path")
        if t and paths.repo(paths.resolve(t, cwd)):
            return f"Read of {t} would bring repo content into the coordinator"
        return None
    # Grep / Glob recurse from their root.
    raw = inp.get("path") or cwd
    root = paths.resolve(raw, cwd)
    roots = [(raw, root)]
    pattern = inp.get("pattern")
    if tool == "Glob" and isinstance(pattern, str) and pattern:
        # A relative pattern (`../aidea/**`) walks from the root, so resolve it there.
        full = (os.path.expanduser(pattern) if pattern.startswith(("/", "~"))
                else os.path.join(root, pattern) if root else None)
        if full:
            roots.append((pattern, paths.resolve(_static_root(full), None)))
    for label, p in roots:
        if paths.covers_repo(p):
            return f"{tool} over {label} would bring repo content into the coordinator"
    return None


def _is_opt(a):
    return a.startswith("-") and a != "-"


def _git_parse(args, cur, paths):
    """(effective dir, subcommand, rest, dirs, global options) for `git <args>`.

    The -C dir (separate, `-C=x` or attached `-Cx`; each relative one against the one
    before), the git dir and the work tree are tracked separately, never one over
    another. git chdirs on each -C as it parses and resolves a relative --git-dir or
    --work-tree later, against the final -C dir; each is resolved there AND against the
    -C dir in force where it appears, and both land in dirs.
    effective dir: the work tree when given, else the git dir, else the -C dir; None when
    a given --git-dir/--work-tree cannot be resolved.
    dirs: the -C dir and every --git-dir/--work-tree resolution, for "does any of them
    name the primary home (or a repo)".
    global options: (name, has `=value`) of each option before the subcommand."""
    cdir, k, raw, globs = cur, 0, [], []
    while k < len(args) and _is_opt(args[k]):
        a = args[k]
        k += 1
        name, eq, val = a.partition("=")
        if a.startswith("-c") and len(a) > 2:
            name, eq, val = "-c", "=", a[2:]  # attached: -ccore.worktree=/x
        elif name.startswith("-C") and len(name) > 2 and not eq:
            name, val = "-C", name[2:]
        elif not eq and name in GIT_OPTS_WITH_VALUE:
            val = args[k] if k < len(args) else ""
            k += 1
        globs.append((name, bool(eq)))
        if name == "-C":
            cdir = paths.resolve(val, cdir)
        elif name in ("--work-tree", "--git-dir"):
            raw.append((name, val, cdir))
    given, dirs = {}, [cdir]
    for name, val, at in raw:
        given[name] = paths.resolve(val, cdir)  # the last one wins, as in git
        dirs += [given[name], paths.resolve(val, at)]
    eff = cdir
    if given:
        eff = given.get("--work-tree", given.get("--git-dir"))
        if None in given.values():
            eff = None
    sub = args[k] if k < len(args) else None
    return eff, sub, args[k + 1:], dirs, globs


def _mutation_targets(cmd, args):
    """Paths a file-mutating command changes. Option values are included (an option's
    value that is not a path resolves to a REPO path only when cwd is REPO, where the
    command acts on the repo anyway)."""
    targets, operands, k = [], [], 0
    while k < len(args):
        a = args[k]
        k += 1
        if a == "--":
            operands.extend(args[k:])
            break
        if a.startswith("--target-directory") or a == "-t":
            val = a.partition("=")[2] if "=" in a else (args[k] if k < len(args) else "")
            k += 0 if "=" in a else 1
            targets.append(val)
        elif _is_opt(a):
            continue
        else:
            operands.append(a)
    if cmd in DEST_ONLY:
        return targets or operands[-1:]
    return targets + operands


def _bad_long_opt(name, bad):
    """True when option `name` (before any `=`) is in bad, or is any `--` prefix of one of
    bad's long names (a bare `--` excepted): git runs a unique prefix as the full option."""
    if name in bad:
        return True
    return (name.startswith("--") and len(name) > 2 and name not in PREFIX_OK
            and any(b.startswith("--") and b.startswith(name) for b in bad))


def _grep_pager_opt(o):
    """True for a `git grep` short option cluster holding -O (`-O<cmd>`, `-nO`), which runs
    a program; the letters after a value-taking short option are its value."""
    if o.startswith("--") or not o.startswith("-"):
        return False
    for ch in o[1:]:
        if ch == "O":
            return True
        if ch in "efmABC":
            return False
    return False


def _git_reason(args, cur, paths):
    """Deny reason for `git <args>` in effective dir cur, or None."""
    eff, sub, rest, dirs, globs = _git_parse(args, cur, paths)
    where = eff or "unknown dir"
    opts = [a for a in rest if _is_opt(a)]
    pos = [a for a in rest if not _is_opt(a)]
    # Reads are judged by the effective dir alone, but a change to the primary home's
    # checkout is denied whichever of the dirs git is pointed at names it.
    primary = any(paths.primary_home(d) for d in dirs)

    def repo_operand(ops):
        return next((o for o in ops if paths.repo(paths.resolve(o, eff))), None)

    def mutation(label=None):
        label = label or f"git {sub}"
        if primary:
            return (f"`{label}` is not allowed in the primary home clone ({paths.home}): "
                    "it may change its checkout. Change the home in a home worktree")
        if eff is None or any(paths.repo(d) for d in [eff] + dirs):
            return f"`{label}` in {where} would change a repo"
        hit = repo_operand(pos)
        return f"`{label} {hit}` would change a repo" if hit else None

    if primary:
        bad = next((n + ("=" if eq else "") for n, eq in globs
                    if n == "-c" or _bad_long_opt(n, ("--config-env",))
                    or (eq and _bad_long_opt(n, ("--exec-path",)))),
                   None)
        if bad is None:
            bad = next((o for o in opts
                        if _bad_long_opt(o.partition("=")[0], PRIMARY_HOME_BAD_OPTS)
                        or (sub in UPLOAD_PACK_U and (
                            o == "-u" or _bad_long_opt(o.partition("=")[0],
                                                       ("--update-head-ok",))))
                        or (sub == "grep" and _grep_pager_opt(o))),
                       None)
        if bad is not None:
            return (f"`git ... {bad}` is not allowed in the primary home clone "
                    f"({paths.home}): it can write files or run a program there")

    if primary and sub is not None:
        action = pos[0] if pos else None
        if (sub not in PRIMARY_HOME_GIT
                or action not in PRIMARY_HOME_ACTIONS.get(sub, (action,))):
            return mutation()

    if sub == "push":
        # Branch deletion is close-out, allowed anywhere: `--delete`/`-d`, or every
        # refspec after the remote is `:<branch>`.
        if "--delete" in opts or "-d" in opts or (
                len(pos) >= 2 and all(r.startswith(":") for r in pos[1:])):
            return None
        if not paths.home_worktree(eff):
            return f"`git push` outside a home worktree ({where}) would change a repo"
        return None
    if sub == "commit":
        if not paths.home_worktree(eff):
            return f"`git commit` outside a home worktree ({where}) would change a repo"
        return None
    if sub == "worktree":
        action = pos[0] if pos else None
        if action in ("list", "prune"):
            return None
        if action == "remove":
            forced = any(a in ("--force", "-f") or re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", a)
                         for a in opts)
            if forced and (primary or eff is None or paths.repo(eff)
                           or repo_operand(pos[1:])):
                return f"`git worktree remove --force` in {where} discards repo work"
            return None
        if action in ("add", "move", "lock", "unlock", "repair"):
            if primary and action != "add":
                return mutation(f"git worktree {action}")
            if eff is None or paths.repo(eff):
                return f"`git worktree {action}` in {where} would change a repo"
            hit = repo_operand(pos[1:])
            if hit:
                return f"`git worktree {action} {hit}` would change a repo"
        return None
    if sub == "branch":
        if (not rest or any(o in ("-d", "-D", "--delete") for o in opts)
                or "--list" in opts or "-l" in opts):
            return None
        names, k, readonly = [], 0, True
        while k < len(rest):
            a = rest[k]
            k += 1
            if not _is_opt(a):
                names.append(a)
            elif a in BRANCH_FILTERS:
                # --format/--sort/--points-at always take a value (`--sort -committerdate`);
                # --merged/--contains and their negations take an optional commit.
                if k < len(rest) and (a in ("--format", "--sort", "--points-at")
                                      or not _is_opt(rest[k])):
                    k += 1  # its value, not a branch name
            elif not (a in BRANCH_READONLY or re.fullmatch(r"-[arv]+", a)
                      or a.partition("=")[0] in BRANCH_FILTERS):
                readonly = False
        if readonly and not names:
            return None
        return mutation()
    if sub == "config":
        if any(o.startswith("--get") or o in ("--list", "-l") for o in opts):
            return None
        if len(pos) == 1 and not any(o.partition("=")[0] in CONFIG_WRITES for o in opts):
            return None  # `git config <key>` reads the key
        return mutation()
    if sub in ("pull", "merge") and "--ff-only" in opts and not (
            primary and any(o == "-r" or o.startswith("--rebase") for o in opts)):
        return None
    if sub in GIT_MUTATORS:
        return mutation()

    patch = sub == "log" and any(
        a in ("-p", "-u") or a.startswith("--patch") for a in rest)
    if sub in GIT_CONTENT or patch:
        if paths.repo(eff):
            return f"`git {sub}` in {eff} would bring repo content into the coordinator"
        hit = repo_operand(pos)
        if hit:
            return f"`git {sub} {hit}` would bring repo content into the coordinator"
    return None


_REPO_PART = r"[A-Za-z0-9._-]+"
_REPO_URL = re.compile(r"(?:https?|ssh)://(?:[^@/\s]*@)?([A-Za-z0-9.-]+)(?::\d*)?/(.*)",
                       re.I)
_REPO_SCP = re.compile(r"(?:[^@/:\s]+@)?([A-Za-z0-9.-]+):(?!/)(.*)")


def _repo_id(value, default_host="github.com"):
    """(host, owner, repo) named by a git remote URL or a gh -R value, or None.
    Forms: https:// and ssh:// URLs, scp-style `git@host:owner/repo`, `host/owner/repo`
    and `owner/repo` (host default_host; with default_host None, a hostless value is
    None). Host and owner are lowercased; a trailing `/` and `.git` are dropped. Anything
    else, nested groups included, is None."""
    if not isinstance(value, str):
        return None
    s = value.strip().strip("'\"")
    m = _REPO_URL.fullmatch(s) or _REPO_SCP.fullmatch(s)
    if m:
        host, path = m.groups()
        parts = path.rstrip("/").split("/")
    else:
        parts = s.rstrip("/").split("/")
        host = default_host if len(parts) == 2 else parts.pop(0) if len(parts) == 3 else ""
    if len(parts) != 2 or not host or not re.fullmatch(r"[A-Za-z0-9.-]+", host):
        return None
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not all(re.fullmatch(_REPO_PART, x) and x.strip(".") for x in (owner, repo)):
        return None
    return host.lower(), owner.lower(), repo


def _home_origin(paths):
    """_repo_id of the coordinator home's `origin`, or None when it cannot be read or
    parsed. Local only: `git remote get-url` makes no network call. The ceiling stops git
    from using a parent repo's origin when the home is not a repo itself; inherited
    variables that point git at another repo or config are removed."""
    env = {k: v for k, v in os.environ.items()
           if not (k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                         "GIT_NAMESPACE") or k.startswith("GIT_CONFIG"))}
    env.update(GIT_CEILING_DIRECTORIES=os.path.dirname(paths.home),
               GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    try:
        out = subprocess.run(["git", "-C", paths.home, "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=2, env=env,
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return _repo_id(out.stdout) if out.returncode == 0 else None


def _gh_reason(args, cur, paths, env_set=()):
    """Deny reason for `gh <args>`, or None. -R/--repo is lifted out first, wherever it
    sits, so its value is never mistaken for the subcommand. `gh pr create -R` must name
    the home's origin (host/owner/repo; a hostless value means $GH_HOST, else
    github.com, as gh does); an unreadable origin denies it (fail closed, see the module
    docstring). env_set: the GH_ENV names the command line sets for this call; with one,
    a hostless -R is denied, and with GH_REPO, so is a missing -R."""
    repo_flag, rest, k = None, [], 0
    while k < len(args):
        a = args[k]
        k += 1
        if a in ("-R", "--repo"):
            repo_flag = args[k] if k < len(args) else ""
            k += 1
        elif a.startswith("--repo="):
            repo_flag = a.partition("=")[2]
        elif a.startswith("-R") and len(a) > 2:
            repo_flag = a[2:].removeprefix("=")
        else:
            rest.append(a)
    pos = [a for a in rest if not _is_opt(a)]
    group, action = (pos + [None, None])[:2]

    if group == "pr" and action == "create":
        if repo_flag is None and "GH_REPO" in env_set:
            return ("`gh pr create` with GH_REPO set on the command line and no -R cannot "
                    "be checked: pass -R <host>/<owner>/<repo> instead")
        if (repo_flag is not None and env_set and _repo_id(repo_flag, None) is None
                and _repo_id(repo_flag) is not None):
            return (f"`gh pr create -R {repo_flag}` with {'/'.join(sorted(env_set))} set on "
                    "the command line cannot be checked: name the host in -R "
                    "(<host>/<owner>/<repo>)")
        if repo_flag is not None:
            origin = _home_origin(paths)
            if origin is None:
                return (f"`gh pr create -R {repo_flag}` cannot be checked: the coordinator "
                        f"home's origin ({paths.home}) could not be read")
            host = (os.environ.get("GH_HOST") or "").strip() or "github.com"
            if _repo_id(repo_flag, host) != origin:
                return (f"`gh pr create -R {repo_flag}` opens a PR outside the home repo "
                        f"({'/'.join(origin)})")
            return None
        if not paths.home_worktree(cur):
            return (f"`gh pr create` outside a home worktree ({cur or 'unknown dir'}) "
                    "opens a repo PR")
        return None
    if group == "pr" and action == "diff":
        return "`gh pr diff` brings repo content into the coordinator"
    if group == "run" and action == "download":
        return "`gh run download` pulls CI artifacts into the coordinator"
    if group == "run" and action == "view" and any(
            a.partition("=")[0] in ("--log", "--log-failed") for a in rest):
        return "`gh run view --log` pulls CI logs into the coordinator"
    if group == "api" and any(s in p for p in pos[1:] for s in GH_API_CONTENT):
        return "`gh api` for logs or archives brings repo content into the coordinator"
    return None


def _reader_operands(cmd, args, rb):
    """(file operands, option values) of a content reader. The first positional of a
    pattern/script reader is not a file unless -e/-f style flags supply the script.
    Value flags come from read-budget-gate's VALUE_FLAGS plus EXTRA_VALUE_FLAGS."""
    base = ALIASES.get(cmd, cmd)
    vflags = tuple(rb.VALUE_FLAGS.get(base, ())) + EXTRA_VALUE_FLAGS.get(base, ())
    sflags = rb.SCRIPT_FLAGS.get(base, ("-f", "--from-file") if base == "yq" else ())
    fflags = FILE_VALUE_FLAGS.get(base, ())
    ops, vals, has_script, j = [], [], False, 0
    if base == "find":
        # Paths come first; the expression starts at the first -x, ( or !.
        while j < len(args) and not (args[j][:1] in ("-", "(", "!") and args[j] != "-"):
            ops.append(args[j])
            j += 1
        return ops, vals
    while j < len(args):
        a = args[j]
        if a == "--":
            ops.extend(args[j + 1:])
            break
        if _is_opt(a):
            if a in sflags or any(a.startswith(f + "=") for f in sflags if f[:2] == "--"):
                has_script = True
            if base == "jq" and a in rb.JQ_TWO_VALUE:
                j += 3
                continue
            # Option values count as paths only for file flags, or when they look like a
            # path: `head -n 5` in a repo cwd must not resolve "5" to a repo file.
            name, eq, val = a.partition("=")
            if a in vflags:
                if j + 1 < len(args) and (a in fflags or "/" in args[j + 1]):
                    vals.append(args[j + 1])
                j += 2
                continue
            if eq and (name in fflags or "/" in val or val.startswith("~")):
                vals.append(val)
            j += 1
            continue
        ops.append(a)
        j += 1
    if base in FIRST_IS_SCRIPT and not has_script and ops:
        ops = ops[1:]
    return [o for o in ops if o != "-"], vals


def _reader_reason(cmd, args, cur, piped, paths, rb):
    ops, vals = _reader_operands(cmd, args, rb)
    recursive = (cmd in RECURSIVE or cmd == "ls"
                 or (ALIASES.get(cmd, cmd) in ("grep", "egrep", "fgrep") and any(
                     a in ("--recursive", "--dereference-recursive")
                     or re.fullmatch(r"-[A-Za-z]*[rR][A-Za-z]*", a) for a in args)))
    for o in ops + vals:
        p = paths.resolve(o, cur)
        if paths.repo(p) or (recursive and paths.covers_repo(p)):
            return f"`{cmd} {o}` would bring repo content into the coordinator"
    if ops:
        return None
    # No path operand: stdin, unless the reader walks the current directory.
    walks_cwd = (cmd in CWD_READERS or cmd == "ls"
                 or (recursive and cmd != "rg") or (cmd == "rg" and not piped))
    if walks_cwd and (paths.covers_repo(cur) if recursive else paths.repo(cur)):
        return f"`{cmd}` in {cur} would bring repo content into the coordinator"
    return None


def _segment_reason(cmd, args, cur, piped, paths, rb, gh_env=()):
    """Deny reason for one simple command running in effective dir `cur`, or None.
    piped: the command reads the previous pipeline stage on stdin. gh_env: the GH_ENV
    names set for this command (see _gh_reason)."""
    if cmd in CLOUD_CLIS:
        return f"`{cmd}` output is diagnostic content that belongs in a worker"
    if cmd == "git":
        return _git_reason(args, cur, paths)
    if cmd == "gh":
        return _gh_reason(args, cur, paths, gh_env)
    if cmd in FILE_MUTATORS:
        for a in _mutation_targets(cmd, args):
            if paths.repo(paths.resolve(a, cur)):
                return f"`{cmd} {a}` would change a repo"
        return None
    recursive_ls = cmd == "ls" and any(
        a == "--recursive" or re.fullmatch(r"-[A-Za-z0-9]*R[A-Za-z0-9]*", a) for a in args)
    if cmd in CONTENT_READERS or recursive_ls:
        return _reader_reason(cmd, args, cur, piped, paths, rb)
    return None


def _segments(shell, dg):
    """[(simple command text, piped)] in order; piped means the previous separator was
    a lone `|`. Backtick bodies follow, unpiped."""
    out, last, prev = [], 0, None
    for m in dg._SEG_SPLIT.finditer(shell):
        out.append((shell[last:m.start()], prev == "|"))
        prev, last = m.group(0), m.end()
    out.append((shell[last:], prev == "|"))
    for inner in dg._BACKTICK.findall(shell):
        out.extend((s, False) for s in dg._SEG_SPLIT.split(inner.replace("`", " ")))
    return out


def _bash_reason(command, cwd, paths, dg, rb):
    """Deny reason for a Bash command line, or None. Best effort, built on
    delegation-gate's scanner: heredoc bodies dropped, quotes neutralized (a quoted span
    with spaces becomes an unresolvable placeholder), redirects removed, then split into
    simple commands on && || ; | & ( ) newlines and braces. `cd`/`pushd` move the
    effective dir for every LATER command (subshell scope is not restored: over-approx).
    """
    if not isinstance(command, str) or not command.strip():
        return None
    cur = paths.resolve(cwd, None)
    dirs = [cur]

    shell, _docs = dg._scan_shell(command)
    inputs = []

    def strip_redirect(m):
        if m.group(1) == "<" and m.group(2):
            inputs.append(m.group(2))  # `cmd < file`: a content read of file
        return " "

    shell = dg._REDIR.sub(strip_redirect, shell)
    # GH_ENV names assigned or exported by an earlier segment stay set for later gh calls
    # (over-approx: subshell scope is not restored, as for cd).
    gh_sticky = set()

    def gh_names(words):
        return {n for w in words for n in GH_ENV if w.startswith(n + "=")}

    for seg, piped in _segments(shell, dg):
        tokens = seg.split()
        before = list(tokens)
        dg._strip_wrappers(tokens)  # drops `VAR=x` prefixes and `env VAR=x` silently
        if not tokens:
            gh_sticky |= gh_names(before)  # a bare `GH_HOST=x` assignment
            continue
        cmd, args = tokens[0].rsplit("/", 1)[-1], tokens[1:]
        prefix = before[:len(before) - len(tokens)]
        if cmd in EXPORTERS:
            gh_sticky |= gh_names(args)
        if ((cmd == "git" and any(RE_GIT_ENV.match(t) for t in prefix))
                or (cmd in EXPORTERS and any(RE_GIT_ENV.match(a) for a in args))):
            return (f"a GIT_* environment variable on a git call (`{seg.strip()}`) can "
                    "point git at another repo, index or config")
        if cmd in ("cd", "pushd"):
            target = next((a for a in args if not _is_opt(a)), "~")
            cur = None if target == "-" else paths.resolve(target, cur)
            dirs.append(cur)
            continue
        why = _segment_reason(cmd, args, cur, piped, paths, rb,
                              gh_sticky | gh_names(prefix))
        if why:
            return why

    for t in inputs:
        for d in dirs:
            if paths.repo(paths.resolve(t, d)):
                return f"reading {t} by redirect would bring repo content into the coordinator"

    # Every write destination must be allowed under EVERY effective dir the command may
    # have been in when it wrote (the payload cwd and each cd target).
    for dest in dg._bash_write_dests(command):
        if dest is None:
            return "a write whose destination could not be determined"
        for d in dirs:
            p = paths.resolve(dest, d)
            if not paths.allowed_write(p):
                return paths.write_reason(f"writing {dest}", p)
    return None


# --- Transcript -------------------------------------------------------------------------


def _records(data):
    out = []
    for line in data.decode("utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _skill_name_matches(name):
    if not isinstance(name, str):
        return False
    name = name.strip().lstrip("/")
    return name == SKILL or name.endswith(":" + SKILL)


def _skill_succeeded(tid, idx, records, dg):
    """True only when a LATER main-chain tool_result for tid exists and is not is_error.
    No id, or no result yet, is not a load. (read-budget-gate's _skill_ok treats an
    absent result as success; that is right for its window, wrong for activation.)"""
    if not isinstance(tid, str) or not tid:
        return False
    for rec in records[idx + 1:]:
        if rec.get("type") != "user" or rec.get("isSidechain"):
            continue
        blocks = dg._content(rec)
        for blk in blocks if isinstance(blocks, list) else []:
            if (isinstance(blk, dict) and blk.get("type") == "tool_result"
                    and blk.get("tool_use_id") == tid):
                return blk.get("is_error") is not True
    return False


def _genuine_user_text(rec, dg):
    """Text of a genuine user message, or None if rec is not one.

    Not genuine: any NOT_GENUINE_FLAGS flag set, promptSource "system" (string OR list
    content), text opening with a harness prefix (<system-reminder>, <task-notification>,
    <local-command...>), a first non-blank line opening with a T3_WAKE_PREFIXES entry,
    or a list carrying a tool_result block. A non-genuine record neither lifts nor ends
    an override window. List content without a
    tool_result DOES count (a message with an attached image is written that way):
    skipping it would let an older "coordinator: solo" outlive the new message."""
    if rec.get("type") != "user" or any(rec.get(f) for f in NOT_GENUINE_FLAGS):
        return None
    if rec.get("promptSource") == "system":
        return None
    content = dg._content(rec)
    if isinstance(content, str):
        text = content
    elif isinstance(content, list) and content:
        blocks = [b for b in content if isinstance(b, dict)]
        if any(b.get("type") == "tool_result" for b in blocks):
            return None
        text = "\n".join(b.get("text") for b in blocks
                         if b.get("type") == "text" and isinstance(b.get("text"), str))
    else:
        return None
    if any(text.lstrip().startswith(p) for p in dg.HARNESS_PREFIXES):
        return None
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if first.startswith(T3_WAKE_PREFIXES):
        return None
    return text


def _slash_command(text, rb):
    """The `/name` a genuine user message invokes as a slash command, or None."""
    s = RE_COMMAND_MESSAGE.sub("", text.lstrip(), count=1)
    if not rb.RE_COMMAND_NAME.match(s):
        return None
    m = RE_COMMAND_NAME_VALUE.search(s)
    return m.group(1) if m else None


def active(records, dg, rb):
    for i, rec in enumerate(records):
        if rec.get("isSidechain"):
            continue
        content = dg._content(rec)
        if rec.get("type") == "user" and isinstance(content, str):
            text = _genuine_user_text(rec, dg)
            if text is not None and _skill_name_matches(_slash_command(text, rb)):
                return True
        elif rec.get("type") == "assistant" and isinstance(content, list):
            for b in content:
                if not (isinstance(b, dict) and b.get("type") == "tool_use"
                        and b.get("name") == "Skill"):
                    continue
                inp = b.get("input")
                if (isinstance(inp, dict) and _skill_name_matches(inp.get("skill"))
                        and _skill_succeeded(b.get("id"), i, records, dg)):
                    return True
    return False


def overridden(records, dg):
    for rec in reversed(records):
        text = _genuine_user_text(rec, dg)
        if text is not None:
            return bool(RE_OVERRIDE.search(text))
    return False


# --- Entry ------------------------------------------------------------------------------


def main():
    global _PARSED
    if os.environ.get("CLAUDE_COORDINATOR_GATE", "").lower() == "off":
        allow("disabled via CLAUDE_COORDINATOR_GATE=off")
    try:
        raw = sys.stdin.read()
    except Exception:
        allow("stdin unreadable")
    if not raw or not raw.strip():
        allow("empty stdin")
    try:
        payload = json.loads(raw)
    except Exception:
        allow("stdin not JSON")
    if not isinstance(payload, dict):
        allow("payload not an object")
    _PARSED = True

    # Subagent: BOTH keys as non-empty strings, or a /subagents/ transcript path. Same
    # rule and rationale as delegation-gate.py main() (a main session launched with a
    # settings agent carries agent_type alone).
    transcript = payload.get("transcript_path")
    agent_id, agent_type = payload.get("agent_id"), payload.get("agent_type")
    if (isinstance(agent_id, str) and agent_id
            and isinstance(agent_type, str) and agent_type):
        allow("subagent invocation")
    if isinstance(transcript, str) and "/subagents/" in transcript:
        allow("subagent transcript path")

    tool = payload.get("tool_name")
    if tool not in TOOLS_WRITE and tool not in TOOLS_READ and tool != "Bash":
        allow(f"tool not gated: {tool}")
    inp = payload.get("tool_input")
    if not isinstance(inp, dict):
        allow("tool_input not an object")
    cwd = payload.get("cwd")

    try:
        dg = _load_sibling("delegation_gate", DG_PATH)
        rb = _load_sibling("read_budget_gate", RB_PATH)
    except BaseException as exc:
        internal_error(f"sibling load failed: {type(exc).__name__}: {exc}")

    paths = Paths()
    if tool == "Bash":
        why = _bash_reason(inp.get("command"), cwd, paths, dg, rb)
    else:
        why = _file_reason(tool, inp, cwd, paths)
    if not why:
        allow("call is within the coordinator's lane")

    if not isinstance(transcript, str) or not os.path.isfile(transcript):
        allow("no readable transcript: coordinate-threads cannot have been loaded")
    with open(transcript, "rb") as fh:
        data = fh.read()
    if SKILL.encode() not in data:
        allow("transcript never mentions coordinate-threads")
    records = _records(data)
    if not active(records, dg, rb):
        allow("not a coordinator session")
    if overridden(records, dg):
        allow("coordinator: solo in the latest user message")
    deny(why, tool)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as exc:  # Rule 1: fail open, surfaced once the payload parsed
        if _PARSED:
            try:
                print(f"{GATE}: internal error, gate inactive: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
            except BaseException:
                pass
            sys.exit(1)
        sys.exit(0)
