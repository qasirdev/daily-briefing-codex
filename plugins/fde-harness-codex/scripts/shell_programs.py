"""Which programs would a shell command start? Used to spot the ones an agent must not run.

It follows the ways a program is ordinarily started: lists, pipes, `$( )`, `<( )`, `sh -c`,
`eval`, and the wrappers below with their options. Text it cannot follow raises ValueError.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hook_secret_scan import (  # noqa: E402
    FIND_RUNS,
    KEYWORDS,
    SHELLS,
    _is_control,
    _shell_code_index,
    _substitutions,
    _tokens,
)
from shell_reader import WORD_END, Reader, substitution_bodies  # noqa: E402

MAX_DEPTH = 8
MAX_LENGTH = 200_000  # a hook that runs out of time blocks nothing
MAX_WRAPPERS = 20
MARKS = re.compile(r"<<<|&>+|[<>][<>&|]*|\(|\)|\n|[;&|]+")  # a token may hold several, as in `);`
FILE_NUMBER = re.compile(r"\d+(?=[<>])")  # `2>`
ASSIGNMENT = re.compile(r"^\w+(?:\[[^\]]*\])?\+?=")
PREFIXES = {*KEYWORDS, "{", "}", "coproc"}
# Wrappers start the program in their arguments. These options take the next word as a value.
WRAPPER_VALUES: dict[str, set[str]] = {
    "arch": set(),
    "builtin": set(),
    "caffeinate": {"-t", "-w"},
    "command": set(),
    "doas": {"-C", "-u"},
    "env": {"-C", "-P", "-u", "--chdir", "--unset"},
    "exec": {"-a"},
    "gtimeout": {"-k", "-s", "--kill-after", "--signal"},
    "nice": {"-n", "--adjustment"},
    "nohup": set(),
    "setsid": set(),
    "stdbuf": {"-e", "-i", "-o", "--error", "--input", "--output"},
    "sudo": {
        "-C", "-D", "-R", "-T", "-U", "-g", "-h", "-p", "-r", "-t", "-u", "--chdir", "--chroot",
        "--close-from", "--command-timeout", "--group", "--host", "--other-user", "--prompt",
        "--role", "--type", "--user",
    },
    "time": {"-f", "-o", "--format", "--output"},
    "timeout": {"-k", "-s", "--kill-after", "--signal"},
    "uv": {
        "-C", "-P", "-f", "-i", "-p", "-w", "--cache-dir", "--config-file", "--directory",
        "--env-file", "--exclude-newer", "--extra", "--group", "--index", "--no-group",
        "--only-group", "--package", "--project", "--python", "--with", "--with-editable",
        "--with-requirements",
    },
    "watch": {"-n", "--interval"},
    "xargs": {
        "-E", "-I", "-J", "-L", "-P", "-R", "-S", "-a", "-d", "-n", "-s", "--arg-file",
        "--delimiter", "--max-args", "--max-chars", "--max-procs",
    },
    "xcrun": {"--sdk", "--toolchain", "-sdk", "-toolchain"},
}  # fmt: skip
ENV_SPLIT = re.compile(r"^(?:-[a-zA-Z0]*S|--split-string=?)(.*)$", re.DOTALL)


class _Commands:
    """Sorts the tokens of a command line into its simple commands."""

    def __init__(self) -> None:
        self.done: list[list[str]] = []
        self.pipeline: list[list[str]] = []  # held back, as `a|b)` may be a `case` pattern
        self.words: list[str] = []
        self.inputs: list[str] = []
        self.redirect = ""
        self.cases = 0  # open `case`s, in which a `)` ends a pattern
        self.outer: list[int] = []  # the same, for every open `(`

    def mark(self, mark: str) -> None:
        if mark == "(":
            self._next(ends=True)
            self.outer.append(self.cases)
            self.cases = 0
        elif mark == ")" and self.cases:
            self.words, self.pipeline = [], []
        elif mark == ")":
            self._next(ends=True)
            self.cases = self.outer.pop() if self.outer else 0
        elif mark[0] in "<>" or mark.startswith("&>"):
            self.redirect = mark
        else:
            self._next(ends=mark not in {"|", "|&"})

    def word(self, word: str) -> None:
        starts = not self.words or (len(self.words) < 4 and set(self.words) <= PREFIXES)
        if self.redirect:
            if self.redirect == "<<<":
                self.inputs.append(_Input(word))
            self.redirect = ""
            return
        if word == "case" and starts:
            self.cases += 1
            self.done += self.pipeline
            self.pipeline = []
        elif word == "esac" and (starts or (self.words[0] == "case" and self.words[-1] == "in")):
            self.cases = max(0, self.cases - 1)
        self.words.append(word)

    def _next(self, ends: bool) -> None:
        self.redirect = ""
        if self.words:
            self.pipeline.append([*self.words, *self.inputs])
        self.words, self.inputs = [], []
        if ends:
            self.done += self.pipeline
            self.pipeline = []

    def finish(self) -> list[list[str]]:
        self._next(ends=True)
        if self.cases or any(self.outer):
            raise ValueError("cannot follow this `case`")
        return self.done


class _Input(str):
    """Text given to a command with `<<<`, which is not one of its arguments."""


def _is_arithmetic(piece: str) -> bool:
    """Is this `$((1<<2))`, and not a `$( (ls); (ls) )` written without the spaces?"""
    if not (piece.startswith("$((") and piece.endswith("))")):
        return False
    depth = 0
    for ch in piece[3:-2]:
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            return False
    return True


def _lift(command: str) -> tuple[str, list[str]]:
    """The command with a `$` for each unquoted substitution, and the code inside those.

    This keeps `A=$(date)/x` one word, as it is for the shell.
    """
    reader = Reader(Reader(command).code())
    out: list[str] = []
    inside: list[str] = []
    word_start = True
    while reader.more():
        number = FILE_NUMBER.match(reader.text, reader.i) if word_start else None
        word_start = reader.text[reader.i] in WORD_END
        if number:
            reader.take(len(number.group()))
        elif reader.at("\\") or reader.special():
            out.append(reader.take(2))
        elif reader.at("<(") or reader.at(">("):
            reader.take(2)
            inside.append(reader.code(")"))
            out.append(" $ ")
        elif (piece := reader.quoted()) is not None:
            out.append(piece)
        elif (piece := reader.substitution()) is not None:
            inside += substitution_bodies(piece[3:-2] if _is_arithmetic(piece) else piece)
            out.append("$")
        else:
            out.append(reader.take())
    return "".join(out), inside


def _simple_commands(tokens: list[str]) -> list[list[str]]:
    commands = _Commands()
    for token in tokens:
        if token in {"{", "}"} and _is_control(token):
            commands.word(token)
        elif _is_control(token):
            for mark in MARKS.findall(token):
                commands.mark(mark)
        else:
            commands.word(token)
    return commands.finish()


def _takes_next(option: str, takes_value: set[str]) -> bool:
    """Is the word after this option its value? As in `-u me` and `-nu me`, but not `-ume`."""
    if option in takes_value:
        return True
    if option[:2] == "--" or not any(len(name) == 2 for name in takes_value):
        return False
    first = next((i for i, ch in enumerate(option) if i and f"-{ch}" in takes_value), None)
    return first == len(option) - 1


def _skip_options(words: list[str], takes_value: set[str]) -> list[str]:
    i = 0
    while i < len(words) and words[i][:1] == "-" and words[i] != "-":
        if words[i] == "--":
            return words[i + 1 :]
        i += 2 if _takes_next(words[i], takes_value) else 1
    return words[i:]


def _split_string(words: list[str]) -> str | None:
    """The command in `env -S 'command'`, or None. `words` follow the `env`."""
    i = 0
    while i < len(words) and (words[i][:1] == "-" or ASSIGNMENT.match(words[i])):
        split = ENV_SPLIT.match(words[i])
        if split:
            return " ".join([split.group(1), *words[i + 1 :]])
        i += 2 if _takes_next(words[i], WRAPPER_VALUES["env"]) else 1
    return None


def _found(words: list[str]) -> list[list[str]]:
    """The commands in the `-exec` parts of a `find`."""
    commands: list[list[str]] = []
    i = 0
    while i < len(words):
        if words[i] in FIND_RUNS:
            start = i + 1
            while i < len(words) and words[i] not in {";", "+"}:
                i += 1
            commands += _unwrapped(words[start:i])
        i += 1
    return commands


def _unwrapped(words: list[str]) -> list[list[str]]:
    """The command itself, then every command that it starts through a wrapper."""
    found: list[list[str]] = []
    while len(found) < MAX_WRAPPERS:
        i = 0
        while i < len(words) and (words[i] in PREFIXES or ASSIGNMENT.match(words[i])):
            i += 1
        words = words[i:]
        if words[:1] == ["function"]:
            words = words[2:]
            continue
        if not words:
            return found
        found.append(words)
        base, rest = os.path.basename(words[0]), words[1:]
        if base == "find":
            return found + _found(rest)
        if base not in WRAPPER_VALUES:
            return found
        if base == "command" and rest and re.match(r"^-p?[vV]", rest[0]):
            return found  # only asks where it is
        code = _split_string(rest) if base == "env" else None
        if code is not None:
            return [*found, ["eval", code]]
        words = _skip_options(rest, WRAPPER_VALUES[base])
        if base == "env" and words[:1] == ["-"]:
            words = words[1:]
        if base in {"timeout", "gtimeout"}:
            words = words[1:]
        elif base == "uv":
            if words[:1] != ["run"]:
                return found
            words = _skip_options(words[1:], WRAPPER_VALUES[base])
    raise ValueError("too many wrappers")


def _code_in(words: list[str]) -> list[str]:
    """The shell code among a command's arguments."""
    base = os.path.basename(words[0])
    if base == "eval":
        return [" ".join(words[2:] if words[1:2] == ["--"] else words[1:])]
    if base == "watch":
        return [" ".join(_skip_options(words[1:], WRAPPER_VALUES[base]))]
    if base == "trap":
        return words[1:2]
    if base not in SHELLS:
        return []
    at = _shell_code_index(words, 0)
    code = [] if at is None else [words[at]]
    return code + [str(word) for word in words if isinstance(word, _Input)]


def started(command: str) -> list[list[str]]:
    """Every command in the text, as words, with those started inside it."""
    if len(command) > MAX_LENGTH:
        raise ValueError("too long")
    found: list[list[str]] = []
    seen: set[str] = set()
    codes = [command]
    for _ in range(MAX_DEPTH):
        inner: list[str] = []
        for code in codes:
            if code in seen:
                continue
            seen.add(code)
            text, lifted = _lift(code)
            inner += lifted
            tokens = _tokens(text)
            for token in tokens:
                if not _is_control(token):
                    inner += _substitutions(token)
            for simple in _simple_commands(tokens):
                commands = _unwrapped(simple)
                found += commands
                for words in commands:
                    inner += _code_in(words)
        if not inner:
            return found
        codes = inner
    raise ValueError("nested too deeply")


def reads_code(words: list[str]) -> bool:
    """Is this a shell that may be given its commands through a pipe or a heredoc?"""
    return os.path.basename(words[0]) in SHELLS and _shell_code_index(words, 0) is None
