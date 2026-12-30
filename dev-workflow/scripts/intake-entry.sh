#!/usr/bin/env bash
# intake-entry.sh — the pstack-intake entry decision (AC-3, AC-58, AC-68):
# the §5a entry table, self rows first, from the lock owner file and
# coordinator.md.
#
# usage: intake-entry.sh <intake-root> <self-id> --self-title-file <file>
#            --live <id>... [--gone <id>...] [--unresponsive <id>...]
#            [--titles-file <file>]
#
# Before running it the entrant runs the `:` marker with description
# `solo: D4` (crew-gates hooks/delegation-gate.py:7,12-16), since its Write of
# the two title files below is outside every delegation-gate path exemption.
#
# Titles never appear on the command line (AC-81): <self-title-file> holds
# this thread's own title (first non-empty line), written with the Write tool
# to <intake-root>/entry/<self-id>/self-title.md; <titles-file> (titles.md
# beside it) holds one line per live thread that t3_thread_list found whose
# first message carries `predecessor-thread: <Current>` (AC-80 identity):
# `<threadId> <title>`. A thread is live when it is in --live (a stopped thread
# is live) and in neither --gone nor --unresponsive; the Successor-title thread
# is the titles-file thread whose title equals coordinator.md's
# `Successor-title:`, live by the same test; it is "found" when it is in the
# titles file at all.
#
# Reads <intake-root>/owner.lock/owner (`thread <id>`, `generation <n>`; a lock
# dir with no valid thread line is owner `unknown`) and coordinator.md
# (`Current:`, `Generation:`, `State:`, `Successor-title:`,
# `Lock: released|left-held gen <g>`, `Slug:`). First matching row wins:
#
#  1 owner me, active (or no State)            COORDINATOR
#  2 owner me, handing-off, Successor-title = my title   RESUME S3
#  3 owner me, handing-off, successor live     FORWARD <S> unconfirmed
#  4 owner me, handing-off, successor not live RESUME H4 (Lock released) or
#      RESUME H5 (left-held); left-held with the found S --unresponsive:
#      RESUME H5 delete <S>
#  5 owner other, owner live                   FORWARD <owner> unconfirmed
#  5a owner other = left-held owner (Current at the left-held gen),
#      handing-off, Successor-title = my title, owner gone   RESUME S2
#  5b as 5a but successor live (not me)        FORWARD <S> unconfirmed
#  6 owner other or unknown, owner gone        STALE <owner|unknown> <gen|unknown>
#  7 no lock, handing-off, Successor-title = my title     CLAIM
#  8 no lock, handing-off, Current = me, successor live   FORWARD <S> unconfirmed
#  9 no lock, handing-off, Current = me, successor not live   RESUME H5, or
#      RESUME H5 delete <S> for a found S passed --unresponsive
# 10 no lock, handing-off, successor live      FORWARD <S> confirmed
# 11 no lock, handing-off, Current live        FORWARD <Current> confirmed
# 12 no lock otherwise                         CLAIM
#
# Prints the decision, one line. A self row never prints FORWARD <self-id>.
# Exit 0 decided, 2 usage.
set -u
exec python3 -I - "$@" <<'PY'
import os, re, sys

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


def usage(msg):
    print("intake-entry: " + msg + " (see the usage block at the top of intake-entry.sh)", file=sys.stderr)
    sys.exit(2)


def lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().replace("\r\n", "\n").split("\n")


a = sys.argv[1:]
if len(a) < 2:
    usage("expected <intake-root> <self-id> ...")
root, me = a[0], a[1]
if not os.path.isdir(root):
    usage("not a directory: " + root)
if not NAME.match(me):
    usage("bad self-id: " + me)
lists = {"--live": [], "--gone": [], "--unresponsive": []}
files = {}
seen_live = False
i = 2
while i < len(a):
    f = a[i]
    if f in lists:
        seen_live = seen_live or f == "--live"
        i += 1
        while i < len(a) and not a[i].startswith("--"):
            if not NAME.match(a[i]):
                usage("bad thread id: " + a[i])
            lists[f].append(a[i]); i += 1
    elif f in ("--self-title-file", "--titles-file"):
        if i + 1 >= len(a) or not os.path.isfile(a[i + 1]):
            usage(f + " needs an existing file")
        files[f] = a[i + 1]; i += 2
    else:
        usage("unknown argument: " + f + " (titles go only by file)")
if "--self-title-file" not in files or not seen_live:
    usage("--self-title-file <file> and --live <id>... are required")

my_title = next((l.strip() for l in lines(files["--self-title-file"]) if l.strip()), "")
if not my_title:
    usage("self-title file is empty")
titles = []
for l in lines(files["--titles-file"]) if "--titles-file" in files else []:
    if l.strip():
        m = re.match(r"^\s*(\S+)\s+(.*?)\s*$", l)
        if not m or not NAME.match(m.group(1)):
            usage("titles-file line must be `<threadId> <title>`: " + l)
        titles.append((m.group(1), m.group(2)))

gone, unresp = set(lists["--gone"]), set(lists["--unresponsive"])


def live(t):
    return bool(t) and t in lists["--live"] and t not in gone and t not in unresp


owner, ogen = None, None
lockdir = os.path.join(root, "owner.lock")
if os.path.isdir(lockdir):
    owner = "unknown"
    p = os.path.join(lockdir, "owner")
    for l in lines(p) if os.path.isfile(p) else []:
        m = re.match(r"^(thread|generation) (\S+)$", l)
        if m and m.group(1) == "thread" and NAME.match(m.group(2)):
            owner = m.group(2)
        elif m and m.group(1) == "generation" and m.group(2).isdigit():
            ogen = m.group(2)
    if owner == "unknown":
        ogen = None

cf = {}
cpath = os.path.join(root, "coordinator.md")
for l in lines(cpath) if os.path.isfile(cpath) else []:
    m = re.match(r"^(?:- )?(Current|Generation|State|Successor-title|Lock|Slug):\s*(.*?)\s*$", l)
    if m and m.group(1) not in cf:
        cf[m.group(1)] = m.group(2)
state = cf.get("State", "")
handing = state == "handing-off"
cur = cf.get("Current", "")
stitle = cf.get("Successor-title", "")
lock_rec = cf.get("Lock", "")
lh = re.fullmatch(r"left-held gen (\d+)", lock_rec)
s_found = next((t for t, title in titles if stitle and title == stitle), None)
s_live = live(s_found) and s_found != me
i_am_s = bool(stitle) and stitle == my_title


def out(decision, row):
    print(decision)  # row: the entry-table row, for readers of this file
    sys.exit(0)


def resume_h5():
    if s_found and s_found in unresp and s_found != me:
        return "RESUME H5 delete " + s_found
    return "RESUME H5"


if owner == me:
    if not handing:
        out("COORDINATOR", "1")
    if i_am_s:
        out("RESUME S3", "2")
    if s_live:
        out("FORWARD %s unconfirmed" % s_found, "3")
    out(resume_h5() if lh else "RESUME H4", "4")
if owner is not None:
    if owner != "unknown" and live(owner):
        out("FORWARD %s unconfirmed" % owner, "5")
    left_held_owner = (owner != "unknown" and handing and lh and owner == cur
                       and ogen is not None and ogen == lh.group(1))
    if left_held_owner and i_am_s:
        out("RESUME S2", "5a")
    if left_held_owner and s_live:
        out("FORWARD %s unconfirmed" % s_found, "5b")
    out("STALE %s %s" % (owner, ogen if ogen else "unknown"), "6")
if handing:
    if i_am_s:
        out("CLAIM", "7")
    if cur == me:
        if s_live:
            out("FORWARD %s unconfirmed" % s_found, "8")
        out(resume_h5(), "9")
    if s_live:
        out("FORWARD %s confirmed" % s_found, "10")
    if cur and live(cur):
        out("FORWARD %s confirmed" % cur, "11")
out("CLAIM", "12")
PY
