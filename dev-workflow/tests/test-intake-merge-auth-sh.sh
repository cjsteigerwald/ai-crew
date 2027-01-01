#!/usr/bin/env bash
# Merge authorization cases for pstack-intake (AC-41 cases 1, 2, 6 and A-H;
# AC-79; AC-81 case H): runs this repo's own crew-gates/hooks/merge-gate.py
# on PreToolUse payloads and transcripts built with
# crew-gates/tests/merge_gate_records.py (the record builders and the hook
# harness those tests use), and asserts each deny or allow.
#
# Case H payloads, titles, the log note and the prompt live in
# fixtures/intake-merge-auth/, so the command that runs this test names no
# merge word.
# Needs python3. Bash 3.2 compatible.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

INTAKE_TESTS="$HERE" CREW_TESTS="$REPO/crew-gates/tests" \
  python3 - <<'PY'
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.environ["CREW_TESTS"])
from merge_gate_records import (GateCase, agent, dialog, mid_turn, owner,  # noqa: E402
                                said)

FIX = os.path.join(os.environ["INTAKE_TESTS"], "fixtures", "intake-merge-auth")
CONFIG = os.path.join(os.environ["INTAKE_TESTS"], "..", "scripts", "intake-config.sh")
SHA = "0123456789abcdef0123456789abcdef01234567"
CANON = f"gh pr merge 7 -R o/r --match-head-commit {SHA}"
TID = "thread-7"


def offer(mid="m1", status="Status: every row checked, CI green."):
    return said(f"{status}\n\nReady to merge: #7", mid=mid)


class MergeCases(GateCase):
    """AC-41 numbered cases (1, 2, 6) and Revision 4 / 4.1 cases A-G."""

    def test_1_dialog_answer_denied(self):
        self.assertDenied(self.bash(CANON, [offer(), *dialog("merge")]))

    def test_2_relayed_record_denied(self):
        self.assertDenied(self.bash(CANON, [offer(), agent("merge")]))

    def test_6_owner_message_after_revokes(self):
        self.assertDenied(self.bash(CANON, [offer(), owner("merge"), owner("wait, not yet")]))

    def test_A_allow_and_flag_order(self):
        recs = [offer(), owner("merge")]
        self.assertPasses(self.bash(CANON, recs))
        self.assertPasses(self.bash(
            f"gh pr merge 7 -R o/r --squash --match-head-commit {SHA}", recs))
        self.assertDenied(self.bash(
            f"gh pr merge 7 -R o/r --match-head-commit {SHA} --squash", recs))

    def test_B_later_status_message_denied(self):
        recs = [offer(), said("Status: still checking.", mid="m2"), owner("merge")]
        self.assertDenied(self.bash(CANON, recs))

    def test_C_dialog_after_offer_denied(self):
        recs = [offer(), *dialog("Wait"), owner("merge")]
        self.assertDenied(self.bash(CANON, recs))

    def test_D_merge_typed_mid_turn_denied(self):
        recs = [offer(), mid_turn("merge", trailer=False)]
        self.assertDenied(self.bash(CANON, recs))

    def test_E_answered_dialog_then_reoffer_allowed(self):
        recs = [*dialog("Wait"), offer(mid="m5"), owner("merge")]
        self.assertPasses(self.bash(CANON, recs))

    def test_F_placeholder_status_line_denied(self):
        recs = [offer(status="Status: the <item-slug> row is offered."), owner("merge")]
        self.assertDenied(self.bash(CANON, recs))

    def test_G_plain_status_prose_allowed(self):
        recs = [offer(status="Status: the item slug row is offered."), owner("merge")]
        self.assertPasses(self.bash(CANON, recs))


class CaseH(GateCase):
    """Protocol commands as Bash payloads, no transcript (AC-81)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.root = tempfile.mkdtemp(prefix="mga", dir=cls.td.name)
        # fix-gh-auth models an ADOPTED item dir: safe-dir --new refuses a `gh`
        # word (AC-61), and adoption keeps the old docKey, so it is made directly.
        adopted = os.path.join(cls.root, "fix-gh-auth")
        os.mkdir(adopted)
        with open(os.path.join(adopted, "requirements.md"), "w") as fh:
            fh.write("# fix-gh-auth: adopted run\n")
        import subprocess
        made = subprocess.run(["bash", CONFIG, "safe-dir", cls.root, "fix-github-mrg-auth",
                               "--new"], capture_output=True, text=True)
        assert made.returncode == 0, made.stderr
        entry = os.path.join(cls.root, "entry", TID)
        os.makedirs(entry)
        for name, dest in (("log-note.md", os.path.join(cls.root, "log-note.md")),
                           ("prompt.md", os.path.join(entry, "prompt.md"))):
            with open(os.path.join(FIX, name)) as src, open(dest, "w") as out:
                out.write(src.read())
        with open(os.path.join(cls.root, "reply.md"), "w") as fh:
            fh.write("LANDED #7\n")
        with open(os.path.join(FIX, "titles.md")) as fh:
            cls.titles = [t for t in fh.read().splitlines() if t.strip()]
        with open(os.path.join(FIX, "case-h.tsv")) as fh:
            cls.rows = [ln.rstrip("\n").split("\t", 1) for ln in fh
                        if ln.strip() and not ln.startswith("#")]

    def write_titles(self, title):
        entry = os.path.join(self.root, "entry", TID)
        for path in (os.path.join(self.root, "new-title.md"),
                     os.path.join(entry, "self-title.md"), os.path.join(entry, "titles.md")):
            with open(path, "w") as fh:
                fh.write(title + "\n")

    def test_payloads(self):
        self.assertEqual(len(self.titles), 5)
        n = 0
        for expect, tmpl in self.rows:
            for title in (self.titles if "{title}" in tmpl else [None]):
                if title is not None:
                    self.write_titles(title)
                cmd = (tmpl.replace("{root}", self.root).replace("{id}", TID)
                       .replace("{title}", title or "").replace("\\n", "\n"))
                with self.subTest(expect=expect, cmd=cmd):
                    result = self.bash(cmd, None)
                    if expect == "allow":
                        self.assertPasses(result)
                    else:
                        self.assertDenied(result)
                n += 1
        self.assertGreaterEqual(n, 27)
        self.assertEqual(self.gh_calls(), [])


if __name__ == "__main__":
    res = unittest.main(argv=["intake-merge-auth"], exit=False, verbosity=1).result
    print(f"test-intake-merge-auth-sh: {res.testsRun} run, "
          f"{len(res.failures) + len(res.errors)} failed")
    sys.exit(0 if res.wasSuccessful() else 1)
PY
