"""Shell text scanning for merge-gate.py: decoding, comments, continuations, heredocs
and a small tokenizer. Not a shell: it reads just enough to tell which words a simple
command runs, and raises ValueError on text it cannot close (an unterminated quote).

Loaded by merge-gate.py as a sibling; it has no entry point.
"""
import re
from dataclasses import dataclass
from typing import List

RE_ANSI_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{1,2})|\\([0-7]{3})|\\u([0-9a-fA-F]{4})")
RE_HEREDOC_DELIM = re.compile(
    r"""'([^']*)'|"([^"]*)"|\\([A-Za-z_][\w-]*)|([A-Za-z_][\w-]*)""")


def _ansi_escape(m):
    digits = m.group(1) or m.group(3) or m.group(2)
    base = 8 if m.group(2) else 16
    try:
        return chr(int(digits, base))
    except ValueError:
        return m.group(0)


def decode(text):
    """Text for marker detection: continuations joined, ANSI-C numeric escapes decoded,
    then quote characters, backslashes and `$'` dropped."""
    text = text.replace("\\\r\n", "").replace("\\\n", "")
    text = RE_ANSI_ESCAPE.sub(_ansi_escape, text)
    return text.replace("$'", "").translate({ord("'"): None, ord('"'): None, ord("\\"): None})



@dataclass
class Heredoc:
    line: int          # index of the logical code line holding the opener
    quoted: bool
    body: str


def _balanced_end(text, i):
    """Index just past the `)` closing the `$(` / `(` that starts at text[i:i+2] or
    text[i]; quote aware. An unclosed one ends at len(text)."""
    j = i + 2 if text.startswith("$(", i) else i + 1
    depth, q, n = 1, None, len(text)
    while j < n:
        c = text[j]
        if q:
            if c == "\\" and q == '"':
                j += 1
            elif c == q:
                q = None
        elif c == "\\":
            j += 1
        elif c in "'\"":
            q = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return j + 1
        j += 1
    return n


def _scan_line(line, q):
    """(code, quote state, continues, openers) for one physical line. Cuts a comment
    (a `#` that starts a word), drops a trailing backslash continuation, and finds
    heredoc openers outside quotes."""
    out, openers, i, n = [], [], 0, len(line)
    word_start = q is None
    while i < n:
        c = line[i]
        if q:
            out.append(c)
            if q == '"' and c == "$" and line.startswith("$(", i):
                end = _balanced_end(line, i)
                out.append(line[i + 1:end])
                i = end
                continue
            if c == "\\" and q != "'":
                if i + 1 == n:
                    out.pop()
                    return "".join(out), q, True, openers
                out.append(line[i + 1])
                i += 1
            elif c == ('"' if q == '"' else "'"):
                q = None
            i += 1
            continue
        if c == "\\":
            if i + 1 == n:
                return "".join(out), q, True, openers
            out.append(line[i:i + 2])
            i += 2
            word_start = False
            continue
        if c == "#" and word_start:
            break
        if c in "'\"":
            q = c
        elif c == "$" and line.startswith("$'", i):
            q = "$'"
            out.append("$")
            i += 1
            c = "'"
        elif line.startswith("<<", i):
            if line.startswith("<<<", i):
                out.append("<<<")
                i += 3
                word_start = True
                continue
            j = i + 2
            if line[j:j + 1] == "-":
                j += 1
            k = j
            while k < n and line[k] in " \t":
                k += 1
            m = RE_HEREDOC_DELIM.match(line, k)
            if m:
                delim = next(g for g in m.groups() if g is not None)
                quoted = m.group(4) is None
                openers.append((delim, quoted))
                out.append(line[i:m.end()])
                i = m.end()
                word_start = False
                continue
        out.append(c)
        word_start = c in " \t;&|()<>" and q is None
        i += 1
    return "".join(out), q, False, openers


def prepare(command):
    """(code, heredocs, code lines): the command with comments and heredoc bodies removed
    and continuations joined, plus each heredoc body with its delimiter quoting."""
    lines = command.replace("\r\n", "\n").split("\n")
    code_lines, heredocs, pending = [], [], []
    cur, q, i = "", None, 0
    while i < len(lines):
        seg, q, continues, openers = _scan_line(lines[i], q)
        i += 1
        cur += seg
        pending.extend(openers)
        if continues:
            continue
        if q is not None:                 # the newline is inside a quoted string
            cur += "\n"
            continue
        code_lines.append(cur)
        cur = ""
        for delim, quoted in pending:
            body = []
            while i < len(lines):
                nxt = lines[i]
                i += 1
                if nxt.strip() == delim:
                    break
                body.append(nxt)
            heredocs.append(Heredoc(len(code_lines) - 1, quoted, "\n".join(body)))
        pending = []
    if cur:
        code_lines.append(cur)
    return "\n".join(code_lines), heredocs, code_lines


# --- Shell tokenizing -----------------------------------------------------------------------


@dataclass
class Word:
    text: str
    dyn: bool = False     # an expansion, command substitution or backtick in it


@dataclass
class Stage:
    words: List[Word]
    subs: List[str]       # inner code of $(...), `...` and <(...)
    raw: str              # the stage's source text, substitutions included
    sep: str              # the separator before it: "", "&&", "||", ";", "|", "\n", "("..
    depth: int            # parenthesis depth at its start
    procsub: bool


def _ansi_c(text):
    out, i, n = [], 0, len(text)
    simple = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b",
              "f": "\f", "v": "\v", "\\": "\\", "'": "'", '"': '"'}
    while i < n:
        c = text[i]
        if c != "\\" or i + 1 >= n:
            out.append(c)
            i += 1
            continue
        m = RE_ANSI_ESCAPE.match(text, i)
        if m:
            out.append(_ansi_escape(m))
            i = m.end()
        else:
            out.append(simple.get(text[i + 1], text[i + 1]))
            i += 2
    return "".join(out)


class _Lexer:
    def __init__(self, code):
        self.code = code
        self.n = len(code)
        self.i = 0
        self.stages: List[Stage] = []
        self.words: List[Word] = []
        self.subs: List[str] = []
        self.procsub = False
        self.sep = ""
        self.depth = 0
        self.start = 0
        self.stage_depth = 0
        self.last_word_end = -1

    def end_stage(self, sep, new_depth=None):
        if self.words or self.subs or self.procsub:
            raw = self.code[self.start:self.i].strip()
            self.stages.append(Stage(self.words, self.subs, raw, self.sep,
                                     self.stage_depth, self.procsub))
        self.words, self.subs, self.procsub = [], [], False
        self.sep = sep
        if new_depth is not None:
            self.depth = new_depth
        self.stage_depth = self.depth

    def read_word(self):
        """One shell word at self.i; quotes, escapes and substitutions handled."""
        code, n = self.code, self.n
        text, dyn = [], False
        while self.i < n:
            c = code[self.i]
            if c in " \t\n;&|()":
                break
            if c in "<>":
                break
            if c == "\\":
                if self.i + 1 < n:
                    text.append(code[self.i + 1])
                self.i += 2
            elif c == "'":
                j = code.find("'", self.i + 1)
                if j < 0:
                    raise ValueError("unterminated single quote")
                text.append(code[self.i + 1:j])
                self.i = j + 1
            elif c == '"':
                dyn |= self._double_quoted(text)
            elif c == "$" and code.startswith("$'", self.i):
                j = self.i + 2
                while j < n and code[j] != "'":
                    j += 2 if code[j] == "\\" else 1
                if j >= n:
                    raise ValueError("unterminated ANSI-C quote")
                text.append(_ansi_c(code[self.i + 2:j]))
                self.i = j + 1
            elif c == "$" and code.startswith("$(", self.i):
                end = _balanced_end(code, self.i)
                inner_end = end - 1 if end <= n and code[end - 1:end] == ")" else end
                self.subs.append(code[self.i + 2:inner_end])
                text.append("$SUB")
                dyn = True
                self.i = end
            elif c == "$" and code.startswith("${", self.i):
                j = code.find("}", self.i)
                j = n if j < 0 else j + 1
                text.append(code[self.i:j])
                dyn = True
                self.i = j
            elif c == "`":
                j = code.find("`", self.i + 1)
                if j < 0:
                    raise ValueError("unterminated backtick")
                self.subs.append(code[self.i + 1:j])
                text.append("$SUB")
                dyn = True
                self.i = j + 1
            elif c == "$" and re.match(r"[A-Za-z_0-9@*#?!$-]", code[self.i + 1:self.i + 2]):
                text.append(c)
                dyn = True
                self.i += 1
            else:
                text.append(c)
                self.i += 1
        return Word("".join(text), dyn)

    def _double_quoted(self, text):
        """Consume "..." at self.i into text; True when it holds an expansion."""
        code, n = self.code, self.n
        dyn, j = False, self.i + 1
        while j < n and code[j] != '"':
            c = code[j]
            if c == "\\" and j + 1 < n:
                nxt = code[j + 1]
                text.append(nxt if nxt in '$`"\\\n' else "\\" + nxt)
                j += 2
            elif c == "$" and code.startswith("$(", j):
                end = _balanced_end(code, j)
                inner_end = end - 1 if code[end - 1:end] == ")" else end
                self.subs.append(code[j + 2:inner_end])
                text.append("$SUB")
                dyn = True
                j = end
            elif c == "`":
                k = code.find("`", j + 1)
                if k < 0:
                    raise ValueError("unterminated backtick")
                self.subs.append(code[j + 1:k])
                text.append("$SUB")
                dyn = True
                j = k + 1
            else:
                if c == "$" and re.match(r"[A-Za-z_0-9@*#?!${-]", code[j + 1:j + 2]):
                    dyn = True
                text.append(c)
                j += 1
        if j >= n:
            raise ValueError("unterminated double quote")
        self.i = j + 1
        return dyn

    def run(self):
        code, n = self.code, self.n
        while self.i < n:
            c = code[self.i]
            if c in " \t":
                self.i += 1
                continue
            if not (self.words or self.subs or self.procsub):
                self.start = self.i
            if c == "\n":
                self.end_stage("\n")
                self.i += 1
            elif c == ";":
                self.end_stage(";")
                self.i += 2 if code.startswith(";;", self.i) else 1
            elif c == "&" and code.startswith("&&", self.i):
                self.end_stage("&&")
                self.i += 2
            elif c == "&" and code.startswith("&>", self.i):
                self.i += 2 + (code[self.i + 2:self.i + 3] == ">")
                self.read_redirect_target()
            elif c == "&":
                self.end_stage("&")
                self.i += 1
            elif c == "|" and code.startswith("||", self.i):
                self.end_stage("||")
                self.i += 2
            elif c == "|":
                self.end_stage("|")
                self.i += 2 if code.startswith("|&", self.i) else 1
            elif c == "(":
                self.end_stage("(", self.depth + 1)
                self.i += 1
            elif c == ")":
                self.end_stage(")", max(0, self.depth - 1))
                self.i += 1
            elif c in "<>" and code.startswith("(", self.i + 1):
                end = _balanced_end(code, self.i + 1)
                self.subs.append(code[self.i + 2:end - 1 if code[end - 1:end] == ")" else end])
                self.words.append(Word("$PSUB", True))
                self.procsub = True
                self.i = end
            elif c in "<>":
                self.redirect()
            else:
                self.words.append(self.read_word())
                self.last_word_end = self.i
        self.end_stage("")
        return self.stages

    def redirect(self):
        """A redirection operator at self.i: drop its fd prefix and read its target."""
        code = self.code
        if (self.words and self.words[-1].text.isdigit() and not self.words[-1].dyn
                and self.last_word_end == self.i):
            self.words.pop()
        op = code[self.i]
        j = self.i + 1
        if code.startswith(op, j):
            j += 1
            if op == "<" and code.startswith("<", j):
                j += 1
        if code[j:j + 1] in ("&", "|") and not code.startswith("&&", j):
            j += 1
        elif op == "<" and code[j:j + 1] == ">":
            j += 1
        self.i = j
        self.read_redirect_target()

    def read_redirect_target(self):
        while self.i < self.n and self.code[self.i] in " \t":
            self.i += 1
        if self.i < self.n and self.code[self.i] not in "\n;&|()<>":
            self.read_word()


def tokenize(code):
    return _Lexer(code).run()
