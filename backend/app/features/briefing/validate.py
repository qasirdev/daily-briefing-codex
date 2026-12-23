"""Code checks on the planner's reply. Problem codes carry positions, never text or ids."""

import json
import re
import unicodedata
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from backend.app.features.briefing.schema import Briefing, BriefingInputs, EventInput, FocusBlock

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
# Our own field names. Any other part of an error's location came from the reply.
_FIELDS = frozenset(
    "date items text label sources priority kind id blocks start end task_id".split()
)

Span = tuple[datetime, datetime]


def parse_reply(text: str) -> Briefing | str:
    """The briefing, or a problem code."""
    body = text.strip()
    if fence := _FENCE_RE.match(body):
        body = fence.group(1).strip()
    try:
        return Briefing.model_validate(json.loads(body))
    except RecursionError:
        return "invalid_json"
    except ValidationError as exc:
        loc = exc.errors()[0]["loc"]
        parts = [str(p) if isinstance(p, int) or p in _FIELDS else "?" for p in loc]
        return "schema:" + (".".join(parts) or "root")
    except ValueError:  # not JSON, or a number too long for Python to read
        return "invalid_json"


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


def _event_times(event: EventInput, tz: ZoneInfo) -> set[str]:
    """Clock times an item may state about the event: its own, and any in its text."""
    known = _times(f"{event.title} {event.location} {event.description}")
    if not event.all_day:
        known |= {f"{_aware(m).astimezone(tz):%H:%M}" for m in (event.start, event.end)}
    return known


def _block_problems(b: Briefing, inputs: BriefingInputs, tz: ZoneInfo) -> Iterator[str]:
    tasks = {t.id for t in inputs.tasks}
    busy = [(_aware(e.start), _aware(e.end)) for e in inputs.events if not e.all_day]
    for pos, block in enumerate(b.blocks):
        if block.task_id not in tasks:
            yield f"block_unknown_task:{pos}"
        span = block_span(block, inputs.date, tz)
        if span is None:
            yield f"block_bad_time:{pos}"
            continue
        if any(_overlaps(span, other) for other in busy):
            yield f"block_clash:{pos}"
        busy.append(span)


def find_problems(b: Briefing, inputs: BriefingInputs) -> list[str]:
    tz = ZoneInfo(inputs.tz)
    wrong_date = ["wrong_date"] if b.date != inputs.date else []
    return [*wrong_date, *_item_problems(b, inputs, tz), *_block_problems(b, inputs, tz)]
