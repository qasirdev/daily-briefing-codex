"""Reads shell text one construct at a time, following quotes, `$( )`, comments and heredocs.

One reader does all of it, because each depends on the others: a `#` is a comment only outside
quotes, and `"$( )"` starts a new level of quoting. Text it cannot follow raises ValueError.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

UNSURE = "cannot follow this shell text"
CASE = re.compile(r"case\s[^\n]*?\sin\s")
SPECIAL = re.compile(r"\$[$!?#*@0-9-]")  # `$$'x'` is `$$` and then a plain `'x'`
WORD_END = " \t\n;&|()<>"
ANSI = re.compile(
    r"\\(?:x([0-9a-fA-F]{1,2})|u([0-9a-fA-F]{1,4})|U([0-9a-fA-F]{1,8})|([0-7]{1,3})|(.))", re.DOTALL
)
ANSI_LETTERS = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r", "t": "\t",
    "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}  # fmt: skip


@dataclass
class Heredoc:
    out: list[str]  # where the operator was written, to be filled in once the body is read
    at: int
    delimiter: str
    quoted: bool
    strip_tabs: bool


def _ansi_char(m: re.Match[str]) -> str:
    for group in (1, 2, 3):
        if m.group(group):
            return chr(int(m.group(group), 16))
    if m.group(4):
        return chr(int(m.group(4), 8) & 0xFF)
    if m.group(5) == "c":
        raise ValueError(UNSURE)
    return ANSI_LETTERS.get(m.group(5), m.group(0))


class Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0
        self.heredocs: list[Heredoc] = []  # opened, body not read yet
        self.backticks = 0

    def at(self, mark: str) -> bool:
        return self.text.startswith(mark, self.i)

    def more(self) -> bool:
        return self.i < len(self.text)

    def take(self, count: int = 1) -> str:
        piece = self.text[self.i : self.i + count]
        self.i += count
        return piece

    def code(self, close: str = "", math: int = 0) -> str:
        """Commands up to and past `close`, without comments, heredocs or line continuations.

        `math` is the bracket depth of an open `(( ))`, where `<<` and `#` mean something else.
        """
        out: list[str] = []
        depth = 0
        waiting = len(self.heredocs)
        word_start = True
        while self.more():
            ch = self.text[self.i]
            if close and ch == close and depth == 0:
                if len(self.heredocs) > waiting:
                    raise ValueError(UNSURE)
                self.take()
                return "".join(out)
            starts, word_start = word_start, False
            if self.at("\\\n"):
                self.take(2)
                word_start = starts
            elif self.at("\\\r\n"):
                self.take(3)
                out.append(" ")
                word_start = True
            elif ch == "\\":
                out.append(self.take(2))
                if self.backticks and out[-1][1:] in {"$", "`", "\\"}:
                    raise ValueError(UNSURE)  # a backtick inside backticks
            elif self.special():
                out.append(self.take(2))
            elif self.at("$[") or (self.at("<<") and self._in_subscript()):
                raise ValueError(UNSURE)  # arithmetic, where `<<` starts no heredoc
            elif (quoted := self.quoted() or self.substitution(in_code=True)) is not None:
                out.append(quoted)
            elif math and (ch == "\n" or (ch == "#" and starts)):
                raise ValueError(UNSURE)  # perhaps `( (` instead
            elif ch == "#" and starts:
                while self.more() and not self.at("\n") and not (self.backticks and self.at("`")):
                    self.take()
            elif self.at("<<") and not self.at("<<<") and not math:
                self._open_heredoc(out)
            elif close == ")" and starts and CASE.match(self.text, self.i):
                raise ValueError(UNSURE)  # its patterns end in a `)` that closes nothing
            else:
                if self.at("((") and not math:
                    math = depth + 1
                depth = max(0, depth + (ch == "(") - (ch == ")"))
                if depth < math:
                    math = 0
                out.append(self.take(3) if self.at("<<<") else self.take())
                word_start = ch in WORD_END
                if ch == "\n":
                    self._read_bodies()
        if close or self.heredocs:
            raise ValueError(UNSURE)
        return "".join(out)

    def quoted(self) -> str | None:
        """The quoted string that starts here, with its quotes; `$'..'` becomes `'..'`."""
        if self.at("'"):
            return self._single()
        if self.at("$'"):
            return self._ansi()
        if self.at('$"'):
            self.take()
        return self._double() if self.at('"') else None

    def substitution(self, in_code: bool = False) -> str | None:
        """The `$( )`, `${ }` or backtick substitution that starts here, or None."""
        if self.at("`"):
            return self._ticks(in_code)
        if self.at("${"):
            return self._braces(in_code)
        if self.at("$(") and not in_code:  # in code, the brackets are followed one by one
            math = int(self.at("$(("))
            self.take(2)
            return f"$({self.code(')', math)})"
        return None

    def special(self) -> bool:
        """Is this `$$`, `$?` or the like? Its second character opens nothing."""
        return SPECIAL.match(self.text, self.i) is not None

    def _in_subscript(self) -> bool:
        """Is a `name[` still open on this line?"""
        line = self.text[self.text.rfind("\n", 0, self.i) + 1 : self.i]
        opened = re.search(r"\w\[", line)
        return opened is not None and line.count("[") > line.count("]")

    def _single(self) -> str:
        end = self.text.find("'", self.i + 1)
        if end < 0:
            raise ValueError(UNSURE)
        return self.take(end + 1 - self.i)

    def _ansi(self) -> str:
        m = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.DOTALL).match(self.text, self.i)
        if m is None:
            raise ValueError(UNSURE)
        self.i = m.end()
        text = ANSI.sub(_ansi_char, m.group(1)).split("\0")[0]
        return "'" + text.replace("'", "'\\''") + "'"

    def _double(self) -> str:
        return self._until('"', self.take(), in_code=False)

    def _braces(self, in_code: bool) -> str:
        return self._until("}", self.take(2), in_code)

    def _until(self, close: str, opening: str, in_code: bool) -> str:
        out = [opening]
        while self.more():
            if self.at(close):
                out.append(self.take())
                return "".join(out)
            if self.at("\\\n"):
                self.take(2)
            elif self.at("\\") or self.special():
                out.append(self.take(2))
                if self.backticks and out[-1] in {"\\$", "\\`", "\\\\"}:
                    raise ValueError(UNSURE)
            elif self.heredocs and self.at("\n"):
                raise ValueError(UNSURE)
            else:
                piece = self.substitution()
                if piece is None and close == "}":
                    # A single quote is plain text in a `"${ }"`.
                    piece = self.quoted() if in_code or self.at('"') else None
                out.append(self.take() if piece is None else piece)
        raise ValueError(UNSURE)

    def _ticks(self, in_code: bool) -> str:
        if in_code:
            self.take()
            self.backticks += 1
            body = self.code("`")
            self.backticks -= 1
            return f"`{body}`"
        m = re.compile(r"`(?:[^`\\]|\\.)*`", re.DOTALL).match(self.text, self.i)
        if m is None:
            raise ValueError(UNSURE)
        return self.take(m.end() - self.i)

    def _open_heredoc(self, out: list[str]) -> None:
        self.take(2)
        strip_tabs = self.at("-")
        if strip_tabs:
            self.take()
        while self.at(" ") or self.at("\t"):
            self.take()
        word, quoted = "", False
        while self.more() and (ch := self.text[self.i]) not in WORD_END:
            if self.at("`") or self.at("$'") or self.at('$"'):
                raise ValueError(UNSURE)
            if self.at("\\"):
                word += self.take(2)[1:]
                quoted = True
            elif self.at("'") or self.at('"'):
                part = (self.quoted() or "")[1:-1]
                if ch == '"' and re.search(r"[$`\\]", part):
                    raise ValueError(UNSURE)
                word += part
                quoted = True
            else:
                word += self.take()
        if not word:
            raise ValueError(UNSURE)
        self.heredocs.append(Heredoc(out, len(out), word, quoted, strip_tabs))
        out.append("")

    def _read_bodies(self) -> None:
        """Turn each heredoc into `<<<"text"`: only the substitutions in its body are commands."""
        for doc in self.heredocs:
            body: list[str] = []
            while True:
                if not self.more():
                    raise ValueError(UNSURE)  # no closing line
                line = self._line(joined=not doc.quoted)
                if (line.lstrip("\t") if doc.strip_tabs else line) == doc.delimiter:
                    break
                body.append(line)
            code = "" if doc.quoted else _substitutions_only("\n".join(body))
            doc.out[doc.at] = f'<<<"__HEREDOC__{code}"'
        self.heredocs.clear()

    def _line(self, joined: bool) -> str:
        line = ""
        while True:
            end = self.text.find("\n", self.i)
            end = len(self.text) if end < 0 else end
            line += self.text[self.i : end]
            self.i = end + 1
            slashes = len(line) - len(line.rstrip("\\"))
            if not (joined and slashes % 2 and self.more()):
                return line
            line = line[:-1]


def _substitutions_only(body: str) -> str:
    reader = Reader(body)
    out: list[str] = []
    while reader.more():
        if reader.at("\\"):
            reader.take(2)
            continue
        piece = reader.substitution()
        if piece is None:
            reader.take()
        else:
            out.append(piece)
    return "".join(out)


def substitution_bodies(text: str) -> list[str]:
    """The commands in every `$( )` and backtick of one word, whose own quotes are gone."""
    reader = Reader(text)
    bodies: list[str] = []
    while reader.more():
        if reader.at("$(") or reader.at("`"):
            ticks = reader.at("`")
            piece = reader.substitution() or ""
            bodies.append(re.sub(r'\\([$`\\"])', r"\1", piece[1:-1]) if ticks else piece[2:-1])
        else:
            reader.take(2 if reader.special() else 1)
    return bodies
