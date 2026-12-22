"""The planner's messages. Untrusted text appears only inside the `<untrusted_data>` block."""

from collections.abc import Sequence
from functools import cache
from pathlib import Path

from backend.app.features.briefing.schema import BriefingInputs
from backend.app.features.screening.screen import render_untrusted

PROMPT_VERSION = "planner_v2"
CALENDAR_MISSING = (
    "The calendar could not be read today. Do not say or imply that there are no events."
)


@cache
def _system_prompt() -> str:
    path = Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md"
    return path.read_text(encoding="utf-8")


def planner_messages(
    inputs: BriefingInputs,
    *,
    degraded: Sequence[str] = (),
    previous_reply: str = "",
    problems: Sequence[str] = (),
) -> tuple[str, str]:
    """The system and user messages; with `problems`, a request to correct `previous_reply`."""
    parts = [f"Briefing date: {inputs.date.isoformat()}\nTimezone: {inputs.tz}"]
    if "calendar" in degraded:
        parts.append(CALENDAR_MISSING)
    parts.append(render_untrusted(inputs.model_dump(mode="json")))
    if problems:
        previous = {"problems": list(problems), "previous_reply": previous_reply}
        parts.append(
            "Your previous reply had the problems listed below; a number is a position in its "
            f"list, counted from 0.\n{render_untrusted(previous)}\n"
            "Reply again with corrected JSON only."
        )
    return _system_prompt(), "\n\n".join(parts)
