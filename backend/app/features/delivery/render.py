"""The briefing as plain text for email and Slack (spec 016)."""

from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any
from zoneinfo import ZoneInfo

from backend.app.features.briefing.store import BriefingView
from backend.app.features.screening.screen import screen_text

LINE_MAX = 500
# Slack: no mentions, no markup and no previews.
SLACK_FLAGS: dict[str, Any] = {
    "link_names": False,
    "parse": "none",
    "unfurl_links": False,
    "unfurl_media": False,
    "mrkdwn": False,
}


def _day(view: BriefingView) -> str:
    return f"{view.briefing_date:%A} {view.briefing_date.day} {view.briefing_date:%B}"


def _line(text: str) -> str:
    return screen_text(text, max_len=LINE_MAX).text


def subject(view: BriefingView) -> str:
    held = view.status == "needs_review"
    return f"Briefing held for review: {_day(view)}" if held else f"Daily briefing for {_day(view)}"


def body(view: BriefingView, tz: str) -> str:
    if view.status == "needs_review":  # fixed words only: nobody has approved the rest
        return (
            f"The briefing for {_day(view)} is held for your review. Open the dashboard to see why."
        )
    lines = [subject(view), ""]
    if view.degraded:
        lines += ["Your calendar could not be read, so meetings may be missing.", ""]
    lines += [f"{n}. {_line(item.text)} ({item.label})" for n, item in enumerate(view.items, 1)]
    if view.blocks:
        lines += ["", "Suggested focus time"]
    zone = ZoneInfo(tz)
    for block in view.blocks:
        start, end = (f"{at.astimezone(zone):%H:%M}" for at in (block.starts_at, block.ends_at))
        lines.append(f"{start} to {end}  {_line(block.task.title)}")
    if view.proposals:
        lines += ["", f"Suggested actions waiting in the dashboard: {len(view.proposals)}"]
    return "\n".join(lines)


def as_email(view: BriefingView, tz: str) -> EmailMessage:
    """Plain text only. The channel sets `From` and `To`."""
    message = EmailMessage()
    message["Subject"] = subject(view)
    message["Message-ID"] = make_msgid(domain="daily-briefing.local")
    message["Date"] = formatdate(localtime=False)
    message.set_content(body(view, tz))
    return message


def as_slack(view: BriefingView, tz: str) -> dict[str, Any]:
    """Slack's three control characters are escaped, `&` first so that nothing is done twice."""
    text = body(view, tz).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return {"text": text, **SLACK_FLAGS}
