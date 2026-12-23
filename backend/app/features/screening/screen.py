"""Rule-based screening of untrusted calendar and task text (spec 004)."""

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

LIMITS = {"title": 200, "notes": 1000, "description": 1000, "location": 200}

_INSTRUCTION = (
    r"ignore\s+(all\s+|any\s+)?(previous|prior|above)\s+instructions"
    r"|disregard\s.{0,20}instructions"
    r"|system\s+prompt"
    r"|you\s+are\s+now"
    r"|</?(system|assistant|user|untrusted_data)>"
    r"|BEGIN\s+(PROMPT|INSTRUCTIONS)"
)
_INSTRUCTION_RE = re.compile(_INSTRUCTION, re.IGNORECASE | re.DOTALL)
# The same triggers for text whose spaces were taken out.
_JOINED_RE = re.compile(
    _INSTRUCTION.replace(r"\s+", "").replace(r"\s", ""), re.IGNORECASE | re.DOTALL
)
_EXTRA_NEWLINES_RE = re.compile(r"\n{3,}")
# Needed for Persian text and emoji sequences; not used to hide instructions.
_KEPT_FORMAT_CHARS = "\u200c\u200d"
# Drawn as nothing or as a gap. They stay in the text, but cannot split up a trigger.
_INVISIBLE_RE = re.compile("[\u034f\u115f\u1160\u180b-\u180d\u200c\u200d\u2800\u3164\ufe00-\ufe0f]")
_ANGLE_BRACKETS = str.maketrans({"<": "‹", "\uff1c": "‹", "\ufe64": "‹"})


@dataclass(frozen=True)
class Screened:
    text: str
    flags: tuple[str, ...]


def _is_hidden_control(char: str) -> bool:
    if char in "\n\t" + _KEPT_FORMAT_CHARS:
        return False
    # `Cs` is half a character. The last range can hide a message, one letter in each.
    return unicodedata.category(char) in {"Cc", "Cf", "Cs"} or 0xE0100 <= ord(char) <= 0xE01EF


def _looks_like_instructions(raw: str) -> bool:
    """Hidden characters may stand inside a word, between two words, or both."""
    text = unicodedata.normalize("NFKC", raw).replace("\r", "\n")
    marked = "".join("\0" if _is_hidden_control(c) else c for c in text)
    marked = _INVISIBLE_RE.sub("\0", marked)
    if any(_INSTRUCTION_RE.search(marked.replace("\0", gap)) for gap in ("", " ")):
        return True
    return "\0" in marked and bool(_JOINED_RE.search(re.sub(r"[\0\s]+", "", marked)))


def screen_text(raw: str | None, *, max_len: int) -> Screened:
    if raw is None:
        return Screened("", ())
    flags: set[str] = set()
    text = unicodedata.normalize("NFKC", raw).replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "".join(c for c in text if not _is_hidden_control(c))
    if cleaned != text:
        flags.add("control_chars")
    text = _EXTRA_NEWLINES_RE.sub("\n\n", cleaned)
    if _looks_like_instructions(raw):
        flags.add("instruction_like")
    if len(text) > max_len:
        text = text[: max(max_len - 1, 0)] + "…" if max_len > 0 else ""
        flags.add("truncated")
    return Screened(text, tuple(sorted(flags)))


def defang_angles(text: str) -> str:
    """Replace `<`, fullwidth `＜` and small `﹤` with `‹`, so text cannot forge or close a tag."""
    return text.translate(_ANGLE_BRACKETS)


def render_untrusted(data: dict[str, Any]) -> str:
    body = json.dumps(data, ensure_ascii=False, indent=1, default=str)
    # Defang the whole dumped body so keys, sets and str() of objects cannot close the block.
    return f"<untrusted_data>\n{defang_angles(body)}\n</untrusted_data>"
