"""Code checks on the planner's reply. Problem codes carry positions, never text or ids."""

import json
import re
import unicodedata
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from backend.app.features.briefing.schema import (
    MAX_PROPOSALS,
    Briefing,
    BriefingInputs,
    EventInput,
    FocusBlock,
    Proposal,
    TaskInput,
)
from backend.app.features.preferences.schemas import PreferenceIn

MIN_BLOCK = timedelta(minutes=15)
_FENCE_RE = re.compile(r"^```(?:json)?[ \t]*\n?(.*?)\n?[ \t]*```$", re.DOTALL)
# 16:45, 16.45, 4:45pm, 4.45 p.m., 5pm and 2026-12-14T16:45:00+00:00 (not the last 00:00),
# but not 14.12.2026 or v1.25.
_TIME_RE = re.compile(
    r"(?:(?<![\w.:])|(?<=\dT))"
    r"(?:(1[0-2]|0?[1-9])(?:[:.]([0-5]\d))?\s*([ap])\.?\s?m\b"
    r"|([01]?\d|2[0-3])[:.]([0-5]\d)"
    r"(?::[0-5]\d(?:\.\d+)?(?:[+-]\d\d:\d\d)?)?(?![.:]?\d))",
    re.IGNORECASE,
)
_NAMED_TIMES = {"noon": "12:00", "midday": "12:00", "midnight": "00:00"}
_NAMED_TIME_RE = re.compile(rf"\b(?:{'|'.join(_NAMED_TIMES)})\b", re.IGNORECASE)
# Links, email addresses and phone numbers: things a person might act on. "Node.js" and
# "plan.pdf" are not: no site address ends like that.
_NOT_A_SITE = r"(?!(?:js|ts|json|pdf|docx?|xlsx?|pptx?|csv|txt|png|jpe?g)\b)"
_LINK_RE = re.compile(
    r"https?://[^\s<>\"]+|[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+"
    rf"|\b(?:[\w-]{{1,63}}\.)+{_NOT_A_SITE}[^\W\d_]{{2,24}}\b(?:/[^\s<>\"]*)?",
    re.IGNORECASE,
)
_LINK_START_RE = re.compile(r"^(?:https?://)?(?:www\.)?")
_PHONE_RE = re.compile(r"\d(?:[ ()./\-]{0,3}\d){7,18}|\b\d{3}[ .\-]\d{4}\b")
_DATE_RE = re.compile(r"\b(?:\d{4}([/.-])\d{1,2}\1\d{1,2}|\d{1,2}([/.-])\d{1,2}\2\d{4})(?!\d)")
# Our own field names. Any other part of an error's location came from the reply.
_FIELDS = frozenset(
    "date items text label sources priority kind id blocks start end task_id reason".split()
)

Span = tuple[datetime, datetime]


def strip_fence(text: str) -> str:
    """The reply without the code fence that some models add."""
    body = text.strip()
    fence = _FENCE_RE.match(body)
    return fence.group(1).strip() if fence else body


class Parsed(NamedTuple):
    briefing: Briefing  # without its proposals
    proposals: list[Any]  # as they came: a bad one must not spoil the plan


def parse_reply(text: str) -> Parsed | str:
    """The plan, or a problem code."""
    body = strip_fence(text)
    try:
        data = json.loads(body)
        proposals = data.pop("proposals", []) if isinstance(data, dict) else []
        plan = Briefing.model_validate(data)
    except RecursionError:
        return "invalid_json"
    except ValidationError as exc:
        loc = exc.errors()[0]["loc"]
        parts = [str(p) if isinstance(p, int) or p in _FIELDS else "?" for p in loc]
        return "schema:" + (".".join(parts) or "root")
    except ValueError:  # not JSON, or a number too long for Python to read
        return "invalid_json"
    return Parsed(plan, proposals if isinstance(proposals, list) else [])


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _local_instant(day: date, clock: str, tz: ZoneInfo) -> datetime | None:
    """The UTC instant of a local time; None if the clocks skip that time on that day."""
    wall = datetime.combine(day, time.fromisoformat(clock))
    instant = wall.replace(tzinfo=tz).astimezone(UTC)
    return instant if instant.astimezone(tz).replace(tzinfo=None) == wall else None


def block_span(block: FocusBlock, day: date, tz: ZoneInfo) -> Span | None:
    """The block as UTC instants, or None when its times do not make sense."""
    start, end = (_local_instant(day, clock, tz) for clock in (block.start, block.end))
    if start is None or end is None or end - start < MIN_BLOCK:
        return None
    return start, end


def _overlaps(a: Span, b: Span) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _item_problems(b: Briefing, inputs: BriefingInputs, tz: ZoneInfo) -> Iterator[str]:
    tasks = {t.id: t for t in inputs.tasks}
    events = {e.id: e for e in inputs.events}
    seen: set[str] = set()
    for pos, item in enumerate(b.items):
        for source in item.sources:
            if source.id not in (tasks if source.kind == "task" else events):
                yield f"unknown_source:{pos}"
        key = " ".join(item.text.split()).casefold()
        if key in seen:
            yield f"duplicate_item:{pos}"
        seen.add(key)
        cited = [_event_text(events[s.id]) for s in item.sources if s.id in events]
        cited += [_task_text(tasks[s.id]) for s in item.sources if s.id in tasks]
        if _invented_contact(item.text, cited):
            yield f"contact_not_in_source:{pos}"
        if item.label == "observed":
            known: set[str] = set()
            for source in item.sources:
                if source.kind == "event" and source.id in events:
                    known |= _event_times(events[source.id], tz)
                elif source.kind == "task" and source.id in tasks:
                    known |= _times(f"{tasks[source.id].title} {tasks[source.id].notes}")
            if not _times(item.text) <= known:
                yield f"time_mismatch:{pos}"


def _times(text: str) -> set[str]:
    """Every clock time in the text, as HH:MM, however it is written."""
    text = unicodedata.normalize("NFKC", text)
    found = {_NAMED_TIMES[name.lower()] for name in _NAMED_TIME_RE.findall(text)}
    for hour12, minute12, half, hour, minute in _TIME_RE.findall(text):
        if half:
            hour, minute = int(hour12) % 12 + 12 * (half in "pP"), minute12 or "00"
        found.add(f"{int(hour):02d}:{minute}")
    return found


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdigit())


def _links(text: str) -> set[str]:
    """Web and email addresses, without what may be left out: `https://`, `www.`, a last `/`."""
    found = (link.casefold().rstrip(".,;:!?)]'") for link in _LINK_RE.findall(text))
    return {_LINK_START_RE.sub("", link).rstrip("/") for link in found}


def _invented_contact(text: str, sources: Collection[str]) -> bool:
    """Whether the text gives a link, address or phone number that no source has."""
    links = {link for source in sources for link in _links(source)}
    sites = {re.split(r"[/?#]", link)[0] for link in links}
    if not _links(text) <= links | sites:
        return True
    plain = _DATE_RE.sub(",", _TIME_RE.sub(",", _LINK_RE.sub(",", text)))
    phones = [_digits(found) for found in _PHONE_RE.findall(plain)]
    return any(not any(phone in _digits(source) for source in sources) for phone in phones)


def _task_text(task: TaskInput) -> str:
    return f"{task.title}\n{task.notes}"


def _event_text(event: EventInput) -> str:
    return f"{event.title}\n{event.location}\n{event.description}"


def _event_times(event: EventInput, tz: ZoneInfo) -> set[str]:
    """Clock times an item may state about the event: its own, and any in its text."""
    known = _times(f"{event.title} {event.location} {event.description}")
    if not event.all_day:
        known |= {f"{_aware(m).astimezone(tz):%H:%M}" for m in (event.start, event.end)}
    return known


def _block_problems(b: Briefing, inputs: BriefingInputs, tz: ZoneInfo) -> Iterator[str]:
    tasks = {t.id: _task_text(t) for t in inputs.tasks}
    busy = [(_aware(e.start), _aware(e.end)) for e in inputs.events if not e.all_day]
    for pos, block in enumerate(b.blocks):
        if block.task_id not in tasks:
            yield f"block_unknown_task:{pos}"
        if _invented_contact(block.text, [tasks.get(block.task_id, "")]):
            yield f"block_contact_not_in_source:{pos}"
        span = block_span(block, inputs.date, tz)
        if span is None:
            yield f"block_bad_time:{pos}"
            continue
        if any(_overlaps(span, other) for other in busy):
            yield f"block_clash:{pos}"
        busy.append(span)


_FIELDS_OF_KIND = {  # what it must have, and what it may have besides
    "create_task": ({"text"}, {"due_date", "priority"}),
    "change_task": ({"task_id"}, {"text", "due_date", "priority"}),
    "finish_task": ({"task_id"}, set[str]()),
    "remember": ({"text"}, set[str]()),
}


def _well_formed(raw: Any) -> Proposal | None:
    try:
        p = Proposal.model_validate(raw)
        if p.text is not None:
            PreferenceIn(text=p.text)
    except ValidationError:
        return None
    needs, may = _FIELDS_OF_KIND[p.kind]
    values = {"task_id": p.task_id, "text": p.text, "due_date": p.due_date, "priority": p.priority}
    given = {name for name, value in values.items() if value is not None}
    fits = needs <= given <= needs | may and not (p.kind == "change_task" and given == needs)
    return p if fits else None


def _changes_nothing(p: Proposal, inputs: BriefingInputs) -> bool:
    text = (p.text or "").strip().casefold()
    if p.kind == "create_task":
        return text in {task.title.casefold() for task in inputs.tasks}
    if p.kind == "remember":
        return text in {wish.casefold() for wish in inputs.preferences}
    task = next((task for task in inputs.tasks if task.id == p.task_id), None)
    return (
        p.kind == "change_task"
        and task is not None
        and p.text in (None, task.title)
        and p.due_date in (None, task.due_date)
        and p.priority in (None, task.priority)
    )


def _long_words(texts: Iterable[str]) -> set[str]:
    text = unicodedata.normalize("NFKC", "\n".join(texts)).casefold()
    seen = "".join(char for char in text if unicodedata.category(char) != "Cf")
    return set(re.findall(r"\w{4,}", seen))


def _from_an_event(p: Proposal, known: Mapping[str, str], cited: Collection[str]) -> bool:
    """Other people write invitations, so a standing wish may borrow no word from one."""
    events = [text for key, text in known.items() if key.startswith("event:")]
    borrowed = _long_words([p.text or ""]) & _long_words(events)
    return any(key.startswith("event:") for key in cited) or bool(
        borrowed - _long_words(known[key] for key in cited)
    )


def _fault(p: Proposal, inputs: BriefingInputs) -> str | None:
    known = {f"task:{t.id}": _task_text(t) for t in inputs.tasks}
    known |= {f"event:{e.id}": _event_text(e) for e in inputs.events}
    cited = [f"{source.kind}:{source.id}" for source in p.sources]
    if p.task_id and f"task:{p.task_id}" not in known:
        return "proposal_unknown_task"
    if any(key not in known for key in cited):
        return "proposal_unknown_source"
    if p.kind == "remember" and _from_an_event(p, known, cited):
        return "proposal_remember_from_event"
    if _invented_contact(f"{p.text or ''}\n{p.reason}", [known[key] for key in cited]):
        return "proposal_contact_not_in_source"
    return "proposal_no_change" if _changes_nothing(p, inputs) else None


def good_proposals(raw: Sequence[Any], inputs: BriefingInputs) -> tuple[list[Proposal], list[str]]:
    """The proposals that pass, and a code for each one that is left out.

    They are optional, so a bad one is dropped. It costs no rewrite and never the briefing.
    """
    kept: list[Proposal] = []
    codes: list[str] = []
    seen: set[str] = set()
    for pos, one in enumerate(raw):
        if len(kept) == MAX_PROPOSALS:
            codes.append(f"proposal_too_many:{pos}")
            continue
        p = _well_formed(one)
        if p is None:
            codes.append(f"proposal_shape:{pos}")
            continue
        about = f"task:{p.task_id}" if p.task_id else (p.text or "").casefold()
        fault = _fault(p, inputs) or ("proposal_duplicate" if about in seen else None)
        if fault:
            codes.append(f"{fault}:{pos}")
        else:
            kept.append(p)
            seen.add(about)
    return kept, codes


def find_problems(b: Briefing, inputs: BriefingInputs) -> list[str]:
    tz = ZoneInfo(inputs.tz)
    wrong_date = ["wrong_date"] if b.date != inputs.date else []
    return [*wrong_date, *_item_problems(b, inputs, tz), *_block_problems(b, inputs, tz)]
