#!/usr/bin/env bash
# intake-mail.sh — pstack-intake mailbox: worker outbox, worker inbox and the
# coordinator's registry mail log (AC-26, AC-27, AC-60, AC-70, AC-73, AC-82).
#
# usage: intake-mail.sh current <intake-root>
#        intake-mail.sh post    <dir> <threadId> <gen> OWNER QUESTION|DONE|MOVED <text-file>
#        intake-mail.sh consume <dir> <threadId> <gen> <R-id>
#        intake-mail.sh effect  <dir> <threadId> <gen> <R-id> <text-file>
#        intake-mail.sh inbox   <dir>
#        intake-mail.sh reply   <dir> <threadId> <gen> <M-id> ANSWER|APPROVED|LANDED <text-file>
#        intake-mail.sh ack      <coord-dir> <threadId> <gen> <M-id>
#        intake-mail.sh handling <coord-dir> <threadId> <gen> <M-id> [land <n>]
#        intake-mail.sh seen     <coord-dir> <threadId> <gen> <id> [<item>]
#        intake-mail.sh question <coord-dir> <threadId> <gen> <item> <text-file>
#        intake-mail.sh nudged   <coord-dir> <threadId> <gen> <item> <id>
#        intake-mail.sh checked  <coord-dir> <threadId> <gen> <item> <pass>
#        intake-mail.sh unacked  <coord-dir>
#        intake-mail.sh status   <coord-dir> [--gone <ids>] [--stopped <ids>] [--successor <item> <id>]...
#        intake-mail.sh fwd-id   <origin-threadId> <text-file>
#
# <dir> is an item dir or a piece dir (<item-dir>/pieces/<piece>). Its id
# prefix is the dir name, or `<item-slug>/<piece>` for a piece dir. Message ids
# are `<prefix>/M-<n>`, reply ids `<prefix>/R-<n>`, coordinator questions
# `<item>/Q-<n>`; a short `M-<n>`, `R-<n>` or `Q-<n>` argument gets <dir>'s
# prefix. <threadId> <gen> name the caller's lock: a worker command (post,
# consume, effect) runs `intake-lock.sh hold <dir> <threadId> <gen>`; a
# coordinator command (reply, ack, handling, seen, question, nudged, checked)
# holds <intake-root>, the `pstack-intake` dir beside the nearest ancestor of
# <dir>. A failed hold prints its reason, writes nothing and exits 1.
#
# Every free text arrives as a <text-file> written with the Write tool, never
# as an argument (AC-81): CRLF becomes LF, trailing blank lines are dropped,
# the first line is the summary (a leading `<KIND>:` is dropped), the rest the
# body. Files are rewritten whole (temp file, then mv) under a per-file mkdir
# mutex `<file>.mutex`. Stamps are UTC `YYYY-MM-DDTHH:MM:SSZ`
# (INTAKE_MAIL_NOW overrides the clock, for tests).
#
# Formats (each record a `- ` line, body lines indented two spaces):
#   <dir>/outbox.md   `- <M-id> | <UTC> | <kind> | <first line>`, then
#                     `  from: <threadId> gen <gen>`, then the body;
#                     `- consumed <R-id> | <UTC>`;
#                     `- effect <R-id> | <UTC> | <first line>`, then the body.
#   <dir>/inbox.md    `- <R-id> re: <M-id|Q-id> | <UTC> | <kind> | <first line>`, body.
#   <coord-dir>/registry.md, section `## Mail log` (added at the end when
#   missing): `- <UTC> | ack | <M-id>`; `- <UTC> | handling | <M-id>` or
#   `... | <M-id> | land #<n>`; `- <UTC> | seen | <id> | <item|->`;
#   `- <UTC> | question | <item>/Q-<n> | <first line>`, body;
#   `- <UTC> | nudged | <item> | <id>`; `- <pass> | checked | <item>`; a
#   `- <UTC> | stale-question | <item> | <M-id>` record is read as progress.
#
# MOVED first lines: `pending <title> gen <g>` or `pending <title> gen <g>
# left-held` (that token order), `now <threadId> gen <g>`, `aborted gen <g>`;
# post refuses any other (exit 2).
#
# current   prints `owner <threadId> gen <g>` (or `owner none`, `owner unknown`)
#           from <intake-root>/owner.lock/owner, then `Current:`,
#           `Generation:`, `State:`, `Successor-title:`, `Lock:`, `Slug:` as
#           coordinator.md holds them (`-` when absent).
# post      prints the new M-id.
# reply     prints `R-<n>`; a reply to an M-id that already has one prints
#           `already R-<n>` and writes nothing (a redo resends it).
# inbox     one line per reply: `new R-<n> re: <M-id> <kind>` (not consumed),
#           `redo R-<n>` (consumed, no effect line: re-check before acting),
#           `done R-<n>` (effect written).
# unacked   one line per unacked message of every item and piece dir under
#           <coord-dir>, and of every dir an item row's `Dir` cell names by an
#           absolute path (an adopted run, intake-adopt.sh): `resend R-<n> re: <M-id>` (reply written), else
#           `moot <M-id>` (a Stale OWNER QUESTION right after a `pending ...
#           gen <g> left-held`, with a later `aborted gen <g>`: ack, never
#           ask), else `ask <M-id>` (an OWNER QUESTION), else `recheck <M-id>` (handling
#           recorded: check the effect before redoing), else `new <M-id> <kind>`.
# seen      exit 0 `seen <id>` when new (recorded); exit 3 `already <item>`.
#           The check and the write share the registry mutex.
# status    read-only. Per item or piece: `<item> active link <id|-> gen <g>`,
#           or `<item> moving from <predecessor> gen <g>` followed by its AC-73
#           verdict lines `<item> wait|nudge <id>|delete <id>|replace`. The
#           worker link and gen update only on a `now` gen above the recorded
#           one, or an `aborted` gen equal to the pending one (the link becomes
#           its sender at the gen of its `from:` line, the gen it re-claimed,
#           when that is higher); any other `aborted` and a `pending` below the
#           recorded gen are stale. `--gone` and
#           `--stopped` take thread ids; a found thread in neither is running.
#           `--successor <item> <id>` names the found Successor-title thread of
#           a moving row; without it the successor is not found. The reference
#           point is the newest of the row's MOVED pending entry, its last
#           `checked` and the successor's last `nudged`; progress is an outbox
#           line or a question/stale-question record stamped after it.
# fwd-id    prints `Forward-id: <origin-threadId>/<sha12>`: the file's bytes,
#           every CRLF changed to LF, trailing whitespace at the end of the file
#           dropped, then one LF; sha256, first 12 hex digits (AC-81 (2)).
#
# Exit 0 done, 1 hold failed or mutex busy (nothing written), 2 usage, 3 seen
# already.
set -u
INTAKE_MAIL_HERE="$(cd "$(dirname "$0")" && pwd)" exec python3 -I - "$@" <<'PY'
import datetime, hashlib, os, re, subprocess, sys, time

HERE = os.environ["INTAKE_MAIL_HERE"]
LOCK = os.path.join(HERE, "intake-lock.sh")
STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
KINDS = ("OWNER QUESTION", "DONE", "MOVED")
RKINDS = ("ANSWER", "APPROVED", "LANDED")
RE_MSG = re.compile(r"^(\S+/M-\d+) \| (" + STAMP + r") \| (OWNER QUESTION|DONE|MOVED) \| (.*)$")
RE_CONS = re.compile(r"^consumed (\S+/R-\d+) \| (" + STAMP + r")$")
RE_EFF = re.compile(r"^effect (\S+/R-\d+) \| (" + STAMP + r") \| (.*)$")
RE_REPLY = re.compile(r"^(\S+/R-\d+) re: (\S+/[MQ]-\d+) \| (" + STAMP + r") \| (\w+) \| (.*)$")
RE_REG = re.compile(r"^(" + STAMP + r") \| ([a-z-]+) \| (.*)$")


def die(code, msg):
    print("intake-mail: " + msg, file=sys.stderr)
    sys.exit(code)


def usage(msg):
    die(2, msg + " (see the usage block at the top of intake-mail.sh)")


def now():
    v = os.environ.get("INTAKE_MAIL_NOW")
    if v:
        if not re.fullmatch(STAMP, v):
            usage("INTAKE_MAIL_NOW is not a UTC stamp: " + v)
        return v
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def name(v, what):
    if not NAME.match(v):
        usage("bad %s: %s" % (what, v))
    return v


def gen(v):
    if not re.fullmatch(r"[1-9][0-9]*", v):
        usage("bad gen: " + v)
    return v


def a_dir(v):
    if not os.path.isdir(v):
        usage("not a directory: " + v)
    return os.path.abspath(v)


def prefix(d):
    parent = os.path.dirname(d)
    if os.path.basename(parent) == "pieces":
        return os.path.basename(os.path.dirname(parent)) + "/" + os.path.basename(d)
    return os.path.basename(d)


def full_id(d, v, kinds):
    m = re.fullmatch(r"(?:(\S+)/)?([%s])-([1-9][0-9]*)" % kinds, v)
    if not m:
        usage("bad id: " + v)
    return (m.group(1) or prefix(d)) + "/" + m.group(2) + "-" + m.group(3)


def read_text(path):
    if not os.path.isfile(path):
        usage("no text file: " + path)
    with open(path, "rb") as f:
        lines = f.read().decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    lines = [l.rstrip() for l in lines]
    while lines and not lines[-1]:
        lines.pop()
    if not lines or not lines[0].strip():
        usage("text file's first line is empty: " + path)
    first = re.sub(r"^(OWNER QUESTION|DONE|MOVED|ANSWER|APPROVED|LANDED):\s*", "", lines[0].strip())
    if not first:
        usage("text file's first line is empty: " + path)
    return first, ["  " + l for l in lines[1:]]


def hold(lockdir, tid, g):
    r = subprocess.run(["bash", LOCK, "hold", lockdir, tid, g], capture_output=True, text=True)
    if r.returncode != 0:
        die(1, "hold failed, nothing written: " + (r.stdout + r.stderr).strip())


def intake_root(d):
    cur = d
    while True:
        cur = os.path.dirname(cur)
        if os.path.isdir(os.path.join(cur, "pstack-intake")):
            return os.path.join(cur, "pstack-intake")
        if cur == os.path.dirname(cur):
            usage("no pstack-intake dir beside any ancestor of " + d)


def read_lines(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().split("\n")


def records(path):
    """[(header, body_lines)] for every `- ` line of the file."""
    out = []
    for l in read_lines(path):
        if l.startswith("- "):
            out.append((l[2:], []))
        elif l.startswith("  ") and out:
            out[-1][1].append(l[2:])
    return out


class Mutex:
    def __init__(self, path):
        self.path = path + ".mutex"

    def __enter__(self):
        for _ in range(200):
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                time.sleep(0.05)
        die(1, "mutex busy, nothing written: " + self.path)

    def __exit__(self, *a):
        os.rmdir(self.path)


def write_whole(path, lines):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip("\n") + "\n")
    os.replace(tmp, path)


def append(path, new, section=None):
    lines = read_lines(path)
    while lines and lines[-1] == "":
        lines.pop()
    if section is None:
        lines += new
    else:
        if section not in lines:
            lines += ["", section] if lines else ["# Registry", "", section]
        s = lines.index(section)
        j = s + 1
        while j < len(lines) and not lines[j].startswith("## "):
            j += 1
        while j - 1 > s and lines[j - 1] == "":
            j -= 1
        lines[j:j] = new
    write_whole(path, lines)


def next_n(path, letter, pref):
    n = 0
    for h, _ in records(path):
        for m in re.finditer(re.escape(pref) + "/" + letter + r"-(\d+)\b", h):
            n = max(n, int(m.group(1)))
    return n + 1


def parse_moved(first):
    t = first.split()
    if not t:
        return None
    if t[0] == "pending":
        lh = t[-1] == "left-held"
        u = t[:-1] if lh else t
        # token order is fixed: `gen <g> left-held`, never `left-held gen <g>`
        if (len(u) >= 4 and u[-2] == "gen" and re.fullmatch(r"[1-9][0-9]*", u[-1])
                and u[-3] != "left-held"):
            return {"phase": "pending", "title": " ".join(u[1:-2]), "gen": int(u[-1]), "left_held": lh}
    if t[0] == "now" and len(t) == 4 and t[2] == "gen" and NAME.match(t[1]) and t[3].isdigit():
        return {"phase": "now", "tid": t[1], "gen": int(t[3])}
    if t[0] == "aborted" and len(t) == 3 and t[1] == "gen" and t[2].isdigit():
        return {"phase": "aborted", "gen": int(t[2])}
    return None


# ---- per-dir readers ------------------------------------------------------

def outbox(d):
    msgs, cons, effs, stamps = [], set(), set(), []
    for h, body in records(os.path.join(d, "outbox.md")):
        m = RE_MSG.match(h)
        if m:
            frm = re.match(r"from: (\S+) gen (\d+)$", body[0]) if body else None
            msgs.append({"id": m.group(1), "stamp": m.group(2), "kind": m.group(3), "first": m.group(4),
                         "tid": frm.group(1) if frm else "unknown", "gen": frm.group(2) if frm else "unknown"})
            stamps.append(m.group(2))
            continue
        m = RE_CONS.match(h)
        if m:
            cons.add(m.group(1)); stamps.append(m.group(2)); continue
        m = RE_EFF.match(h)
        if m:
            effs.add(m.group(1)); stamps.append(m.group(2))
    return msgs, cons, effs, stamps


def inbox_replies(d):
    out = []
    for h, _ in records(os.path.join(d, "inbox.md")):
        m = RE_REPLY.match(h)
        if m:
            out.append({"id": m.group(1), "re": m.group(2), "stamp": m.group(3), "kind": m.group(4)})
    return out


def registry(cd):
    out = []
    for h, _ in records(os.path.join(cd, "registry.md")):
        m = RE_REG.match(h)
        if m:
            out.append((m.group(1), m.group(2), [x for x in m.group(3).split(" | ")]))
    return out


def row_dirs(cd):
    """Absolute `Dir` cells of registry.md's item table (an adopted run's dir
    lies outside <coord-dir>)."""
    out = []
    for l in read_lines(os.path.join(cd, "registry.md")):
        if l.startswith("|"):
            c = [x.strip() for x in l.strip().strip("|").split("|")]
            if len(c) >= 3 and c[2].startswith("/") and os.path.isdir(c[2]):
                out.append(c[2])
    return out


def mail_dirs(cd):
    out, done = [], set()
    items = [os.path.join(cd, e) for e in sorted(os.listdir(cd)) if e != "pstack-intake"]
    for d in items + row_dirs(cd):
        if not os.path.isdir(d) or os.path.realpath(d) in done:
            continue
        done.add(os.path.realpath(d))
        if os.path.isfile(os.path.join(d, "outbox.md")) or os.path.isfile(os.path.join(d, "inbox.md")):
            out.append(d)
        pd = os.path.join(d, "pieces")
        if os.path.isdir(pd):
            out += [os.path.join(pd, p) for p in sorted(os.listdir(pd)) if os.path.isdir(os.path.join(pd, p))]
    return out


def short(rid):
    return rid.rsplit("/", 1)[1]


# ---- subcommands ----------------------------------------------------------

def cmd_current(a):
    if len(a) != 1:
        usage("current takes <intake-root>")
    root = a_dir(a[0])
    lockdir = os.path.join(root, "owner.lock")
    if not os.path.isdir(lockdir):
        print("owner none")
    else:
        t = g = None
        for l in read_lines(os.path.join(lockdir, "owner")):
            m = re.match(r"(thread|generation) (\S+)$", l)
            if m and m.group(1) == "thread":
                t = m.group(2)
            elif m:
                g = m.group(2)
        print("owner unknown" if not t else "owner %s gen %s" % (t, g if g and g.isdigit() else "unknown"))
    fields = coord_fields(root)
    for k in ("Current", "Generation", "State", "Successor-title", "Lock", "Slug"):
        print("%s: %s" % (k, fields.get(k) or "-"))


def coord_fields(root):
    f = {}
    for l in read_lines(os.path.join(root, "coordinator.md")):
        m = re.match(r"^(?:- )?(Current|Generation|State|Successor-title|Lock|Slug|Title):\s*(.*?)\s*$", l)
        if m and m.group(1) not in f:
            f[m.group(1)] = m.group(2)
    return f


def cmd_post(a):
    if len(a) >= 6 and a[3:5] == ["OWNER", "QUESTION"]:
        a = a[:3] + ["OWNER QUESTION"] + a[5:]
    if len(a) != 5:
        usage("post takes <dir> <threadId> <gen> <kind> <text-file>")
    d, tid, g, kind = a_dir(a[0]), name(a[1], "threadId"), gen(a[2]), a[3]
    if kind not in KINDS:
        usage("unknown kind: " + kind)
    first, body = read_text(a[4])
    if kind == "MOVED" and not parse_moved(first):
        usage("MOVED first line must be `pending <title> gen <g> [left-held]`, `now <threadId> gen <g>` or `aborted gen <g>`")
    hold(d, tid, g)
    path = os.path.join(d, "outbox.md")
    with Mutex(path):
        mid = "%s/M-%d" % (prefix(d), next_n(path, "M", prefix(d)))
        append(path, ["- %s | %s | %s | %s" % (mid, now(), kind, first), "  from: %s gen %s" % (tid, g)] + body)
    print(mid)


def find_reply(d, rid):
    for r in inbox_replies(d):
        if r["id"] == rid:
            return r
    usage("no reply %s in %s/inbox.md" % (rid, d))


def cmd_consume(a):
    if len(a) != 4:
        usage("consume takes <dir> <threadId> <gen> <R-id>")
    d, tid, g = a_dir(a[0]), name(a[1], "threadId"), gen(a[2])
    rid = full_id(d, a[3], "R")
    find_reply(d, rid)
    hold(d, tid, g)
    path = os.path.join(d, "outbox.md")
    with Mutex(path):
        _, cons, _, _ = outbox(d)
        if rid in cons:
            print("already consumed " + short(rid)); return
        append(path, ["- consumed %s | %s" % (rid, now())])
    print("consumed " + short(rid))


def cmd_effect(a):
    if len(a) != 5:
        usage("effect takes <dir> <threadId> <gen> <R-id> <text-file>")
    d, tid, g = a_dir(a[0]), name(a[1], "threadId"), gen(a[2])
    rid = full_id(d, a[3], "R")
    first, body = read_text(a[4])
    find_reply(d, rid)
    hold(d, tid, g)
    path = os.path.join(d, "outbox.md")
    with Mutex(path):
        if rid in outbox(d)[2]:
            print("already effect " + short(rid)); return
        append(path, ["- effect %s | %s | %s" % (rid, now(), first)] + body)
    print("effect " + short(rid))


def cmd_inbox(a):
    if len(a) != 1:
        usage("inbox takes <dir>")
    d = a_dir(a[0])
    _, cons, effs, _ = outbox(d)
    for r in inbox_replies(d):
        if r["id"] in effs:
            print("done " + short(r["id"]))
        elif r["id"] in cons:
            print("redo " + short(r["id"]))
        else:
            print("new %s re: %s %s" % (short(r["id"]), r["re"], r["kind"]))


def cmd_reply(a):
    if len(a) != 6:
        usage("reply takes <dir> <threadId> <gen> <M-id> <kind> <text-file>")
    d, tid, g = a_dir(a[0]), name(a[1], "threadId"), gen(a[2])
    mid = full_id(d, a[3], "MQ")
    if a[4] not in RKINDS:
        usage("unknown reply kind: " + a[4])
    first, body = read_text(a[5])
    hold(intake_root(d), tid, g)
    path = os.path.join(d, "inbox.md")
    with Mutex(path):
        for r in inbox_replies(d):
            if r["re"] == mid:
                print("already " + short(r["id"])); return
        rid = "%s/R-%d" % (prefix(d), next_n(path, "R", prefix(d)))
        append(path, ["- %s re: %s | %s | %s | %s" % (rid, mid, now(), a[4], first)] + body)
    print(short(rid))


def coord_write(cd, tid, g, new):
    hold(intake_root(cd), tid, g)
    path = os.path.join(cd, "registry.md")
    with Mutex(path):
        append(path, new, "## Mail log")


def coord_args(a, n, what):
    if len(a) != n:
        usage(what)
    return a_dir(a[0]), name(a[1], "threadId"), gen(a[2])


def cmd_ack(a):
    cd, tid, g = coord_args(a, 4, "ack takes <coord-dir> <threadId> <gen> <M-id>")
    mid = full_id(cd, a[3], "M")
    if "/" not in a[3]:
        usage("ack needs the full <item>/M-<n> id")
    if any(t == "ack" and f[0] == mid for _, t, f in registry(cd)):
        hold(intake_root(cd), tid, g)
        print("already acked " + mid); return
    coord_write(cd, tid, g, ["- %s | ack | %s" % (now(), mid)])
    print("acked " + mid)


def cmd_handling(a):
    if len(a) == 6:
        if a[4] != "land" or not re.fullmatch(r"[1-9][0-9]*", a[5]):
            usage("handling intent must be `land <n>`")
    cd, tid, g = coord_args(a[:4], 4, "handling takes <coord-dir> <threadId> <gen> <M-id> [land <n>]")
    if len(a) not in (4, 6) or "/" not in a[3]:
        usage("handling takes <coord-dir> <threadId> <gen> <item>/M-<n> [land <n>]")
    mid = full_id(cd, a[3], "M")
    rec = "- %s | handling | %s" % (now(), mid) + (" | land #%s" % a[5] if len(a) == 6 else "")
    coord_write(cd, tid, g, [rec])
    print("handling " + mid + (" land #" + a[5] if len(a) == 6 else ""))


def cmd_seen(a):
    if len(a) not in (4, 5):
        usage("seen takes <coord-dir> <threadId> <gen> <id> [<item>]")
    cd, tid, g = a_dir(a[0]), name(a[1], "threadId"), gen(a[2])
    sid = a[3]
    if not re.fullmatch(r"[A-Za-z0-9._:/-]+", sid):
        usage("bad id: " + sid)
    item = name(a[4], "item") if len(a) == 5 else "-"
    hold(intake_root(cd), tid, g)
    path = os.path.join(cd, "registry.md")
    with Mutex(path):
        prev = next(((f[1] if len(f) > 1 else "-") for _, t, f in registry(cd)
                     if t == "seen" and f[0] == sid), None)
        if prev is None:
            append(path, ["- %s | seen | %s | %s" % (now(), sid, item)], "## Mail log")
    if prev is not None:
        print("already " + prev)
        sys.exit(3)
    print("seen " + sid)


def cmd_question(a):
    cd, tid, g = coord_args(a, 5, "question takes <coord-dir> <threadId> <gen> <item> <text-file>")
    item = a[3]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*)?", item):
        usage("bad item: " + item)
    first, body = read_text(a[4])
    hold(intake_root(cd), tid, g)
    path = os.path.join(cd, "registry.md")
    with Mutex(path):
        qid = "%s/Q-%d" % (item, next_n(path, "Q", item))
        append(path, ["- %s | question | %s | %s" % (now(), qid, first)] + body, "## Mail log")
    print(short(qid))


def cmd_nudged(a):
    cd, tid, g = coord_args(a, 5, "nudged takes <coord-dir> <threadId> <gen> <item> <id>")
    item, who = a[3], name(a[4], "thread id")
    coord_write(cd, tid, g, ["- %s | nudged | %s | %s" % (now(), item, who)])
    print("nudged %s %s" % (item, who))


def cmd_checked(a):
    cd, tid, g = coord_args(a, 5, "checked takes <coord-dir> <threadId> <gen> <item> <pass>")
    if not re.fullmatch(STAMP, a[4]):
        usage("<pass> must be a UTC stamp YYYY-MM-DDTHH:MM:SSZ: " + a[4])
    coord_write(cd, tid, g, ["- %s | checked | %s" % (a[4], a[3])])
    print("checked %s %s" % (a[3], a[4]))


def cmd_unacked(a):
    if len(a) != 1:
        usage("unacked takes <coord-dir>")
    cd = a_dir(a[0])
    reg = registry(cd)
    acked = {f[0] for _, t, f in reg if t == "ack"}
    handled = {f[0] for _, t, f in reg if t == "handling"}
    for d in mail_dirs(cd):
        replies = {r["re"]: r["id"] for r in inbox_replies(d)}
        msgs = outbox(d)[0]
        # a ceiling Stale question directly follows its `pending ... gen <g>
        # left-held`; a later `aborted gen <g>` makes it moot
        stale, moot, prev = {}, set(), None
        for m in msgs:
            p = parse_moved(m["first"]) if m["kind"] == "MOVED" else None
            if (m["kind"] == "OWNER QUESTION" and prev and prev["phase"] == "pending"
                    and prev["left_held"]):
                stale[m["id"]] = prev["gen"]
            if p and p["phase"] == "aborted":
                moot.update(q for q, g in stale.items() if g == p["gen"])
            prev = p
        for m in msgs:
            mid = m["id"]
            if mid in acked:
                continue
            if mid in replies:
                print("resend %s re: %s" % (short(replies[mid]), mid))
            elif mid in moot:
                print("moot " + mid)
            elif m["kind"] == "OWNER QUESTION":
                print("ask " + mid)
            elif mid in handled:
                print("recheck " + mid)
            else:
                print("new %s %s" % (mid, m["kind"]))


def take_ids(a, i):
    out = []
    while i < len(a) and not a[i].startswith("--"):
        out.append(name(a[i], "thread id"))
        i += 1
    return out, i


def cmd_status(a):
    if not a:
        usage("status takes <coord-dir> [--gone <ids>] [--stopped <ids>] [--successor <item> <id>]...")
    cd = a_dir(a[0])
    gone, stopped, succ = set(), set(), {}
    i = 1
    while i < len(a):
        if a[i] == "--gone":
            ids, i = take_ids(a, i + 1); gone.update(ids)
        elif a[i] == "--stopped":
            ids, i = take_ids(a, i + 1); stopped.update(ids)
        elif a[i] == "--successor":
            if i + 2 >= len(a):
                usage("--successor takes <item> <id>")
            succ[a[i + 1]] = name(a[i + 2], "thread id"); i += 3
        else:
            usage("unknown status argument: " + a[i])
    reg = registry(cd)
    acked = {f[0] for _, t, f in reg if t == "ack"}
    for d in mail_dirs(cd):
        item = prefix(d)
        msgs, _, _, stamps = outbox(d)
        rec, link, moving = 0, None, None
        for m in msgs:
            if m["kind"] != "MOVED":
                continue
            p = parse_moved(m["first"])
            if p["phase"] == "pending" and p["gen"] >= rec:
                moving = dict(p, pred=m["tid"], stamp=m["stamp"])
            elif p["phase"] == "now" and p["gen"] > rec:
                rec, moving, link = p["gen"], None, p["tid"]
            elif p["phase"] == "aborted" and moving and p["gen"] == moving["gen"]:
                # the predecessor re-claimed (gen g+1) or still holds gen g
                held = int(m["gen"]) if m["gen"].isdigit() else 0
                rec, moving, link = max(p["gen"], held), None, m["tid"]
        if not moving:
            print("%s active link %s gen %s" % (item, link or "-", rec or "-"))
            continue
        print("%s moving from %s gen %d%s" % (item, moving["pred"], moving["gen"],
                                              " left-held" if moving["left_held"] else ""))
        for v in verdicts(item, d, moving, msgs, stamps, reg, acked, gone, stopped, succ.get(item)):
            print("%s %s" % (item, v))


def verdicts(item, d, mv, msgs, stamps, reg, acked, gone, stopped, s):
    base = mv["stamp"]
    marks = list(stamps) + [st for st, t, f in reg
                            if (t == "question" and f[0].rsplit("/", 1)[0] == item)
                            or (t == "stale-question" and f[0] == item)]

    def progress(since):
        return any(x > since for x in marks)

    def last(t, who=None):
        xs = [st for st, tt, f in reg if tt == t and f[0] == item and st >= base
              and (who is None or (len(f) > 1 and f[1] == who))]
        return max(xs) if xs else None

    def open_nudge(who):
        n = last("nudged", who)
        return n is not None and not progress(n)

    ref = max([x for x in (base, last("checked"), last("nudged", s) if s else None) if x])
    answered = {r["re"] for r in inbox_replies(d)}
    awaiting = any(m["kind"] == "OWNER QUESTION" and m["id"] not in answered and m["id"] not in acked
                   for m in msgs) or any(t == "question" and f[0].rsplit("/", 1)[0] == item
                                         and f[0] not in answered for _, t, f in reg)
    p = mv["pred"]
    p_gone = p in gone
    p_running = not p_gone and p not in stopped
    s_found = bool(s) and s not in gone
    s_running = s_found and s not in stopped
    out = []
    if not p_gone and not p_running and (not s_found or (not s_running and not awaiting)):
        out.append(("delete " if open_nudge(p) else "nudge ") + p)
    if s_found and not s_running and not awaiting:
        if open_nudge(s):
            if p_gone and not progress(ref):
                out = ["replace"]
        else:
            out.append("nudge " + s)
    elif not s_found and p_gone and not awaiting and not progress(ref):
        out = ["replace"]
    return out or ["wait"]


def cmd_fwd_id(a):
    if len(a) != 2:
        usage("fwd-id takes <origin-threadId> <text-file>")
    origin = name(a[0], "origin threadId")
    if not os.path.isfile(a[1]):
        usage("no text file: " + a[1])
    with open(a[1], "rb") as f:
        data = f.read().replace(b"\r\n", b"\n").rstrip() + b"\n"
    print("Forward-id: %s/%s" % (origin, hashlib.sha256(data).hexdigest()[:12]))


CMDS = {"current": cmd_current, "post": cmd_post, "consume": cmd_consume, "effect": cmd_effect,
        "inbox": cmd_inbox, "reply": cmd_reply, "ack": cmd_ack, "handling": cmd_handling,
        "seen": cmd_seen, "question": cmd_question, "nudged": cmd_nudged, "checked": cmd_checked,
        "unacked": cmd_unacked, "status": cmd_status, "fwd-id": cmd_fwd_id}

if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
    usage("unknown subcommand: " + (sys.argv[1] if len(sys.argv) > 1 else "(none)"))
CMDS[sys.argv[1]](sys.argv[2:])
PY
