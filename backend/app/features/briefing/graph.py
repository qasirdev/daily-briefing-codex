"""The briefing as a LangGraph graph (specs 005 and 008).

State holds plain JSON data only, never clients or secrets, because it is saved after every step.
Spans and step records carry ids, counts and codes, never text.
"""

import uuid
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Protocol, TypedDict, cast
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph
from opentelemetry.trace import Span, Tracer

from backend.app.features.briefing.prompt import planner_messages
from backend.app.features.briefing.schema import (
    BRIEFING_JSON_SCHEMA,
    Briefing,
    BriefingInputs,
    EventInput,
    TaskInput,
)
from backend.app.features.briefing.store import BriefingStatus, BriefingStore
from backend.app.features.briefing.validate import find_problems, good_proposals, parse_reply
from backend.app.features.calendar.source import (
    CalendarAuthError,
    CalendarError,
    CalendarEvent,
    CalendarScopeError,
    CalendarSource,
)
from backend.app.features.config.settings import AgentRole
from backend.app.features.llm.client import LlmClient, LlmError, LlmReply
from backend.app.features.review.decide import decide as decide_outcome
from backend.app.features.review.decide import disputed
from backend.app.features.review.verdicts import (
    Judgement,
    ReviewRole,
    Verdict,
    entry_keys,
    flagged_keys,
    parse_verdicts,
    review_messages,
    review_schema,
)
from backend.app.features.runs.limits import LimitRecorder, RunLimits, limited_call
from backend.app.features.runs.repo import RunState
from backend.app.features.runs.tracing import StepRecorder, StepResult, set_attrs, traced_step
from backend.app.features.screening.screen import LIMITS, screen_text

MAX_ATTEMPTS = 3  # one plan and two repairs


# Verdicts by entry, as plain JSON: {"item:0": ["ok", "none"]}
Review = dict[str, list[str]]


class BriefingState(TypedDict, total=False):
    run_id: str
    run_date: str
    tz: str
    raw: dict[str, Any]
    degraded: list[str]  # inputs that could not be read, e.g. "calendar"
    inputs: dict[str, Any]
    reply: str
    attempts: int
    draft: dict[str, Any] | None
    problems: list[str]  # codes for the planner, from the code checks or the reviewers
    verifier: Review | None  # None: the reviewer failed
    critic: Review | None
    adversary: Review | None
    verdict: Literal["allow", "repair", "escalate", "block"]
    objections: list[str]  # safety objections to earlier drafts, which hold the briefing
    dropped: list[int]  # proposals that a reviewer doubted
    outcome: Literal["saved", "failed"]
    error_code: str


class RunRecorder(StepRecorder, LimitRecorder, Protocol):
    """The parts of `RunStore` a run uses."""

    async def create_run(self, run_date: date, prompt_version: str) -> uuid.UUID: ...

    async def run_state(self, run_id: uuid.UUID) -> RunState | None: ...

    async def finish_run(
        self,
        run_id: uuid.UUID,
        status: Literal["succeeded", "failed"],
        verdict: Literal["allow", "escalate", "block"] | None,
        error_code: str | None,
    ) -> None: ...

    async def run_ids_before(self, cutoff: date) -> list[uuid.UUID]: ...

    async def mark_degraded(self, run_id: uuid.UUID, degraded: bool = True) -> None: ...

    async def reopen_run(self, run_id: uuid.UUID) -> bool: ...


@dataclass
class GraphDeps:
    load_tasks: Callable[[], Awaitable[list[TaskInput]]]
    load_preferences: Callable[[], Awaitable[list[str]]]
    calendar: CalendarSource
    agents: Mapping[AgentRole, LlmClient]
    store: BriefingStore
    runs: RunRecorder
    limits: RunLimits = field(default_factory=RunLimits)
    tracer: Tracer | None = None


def _event_data(event: CalendarEvent) -> dict[str, Any]:
    return EventInput(
        id=event.id,
        title=event.title,
        start=event.start,
        end=event.end,
        all_day=event.all_day,
        location=event.location or "",
        description=event.description or "",
    ).model_dump(mode="json")


def _screened(entry: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The entry with its text fields cleaned, and what was flagged in them."""
    clean, flags = dict(entry), set[str]()
    for name in LIMITS.keys() & entry.keys():
        result = screen_text(entry[name], max_len=LIMITS[name])
        clean[name] = result.text
        flags.update(result.flags)
    return clean, sorted(flags)


def screen_inputs(raw: dict[str, Any], day: str, tz: str) -> BriefingInputs:
    flagged: dict[str, list[str]] = {}
    cleaned: dict[str, list[dict[str, Any]]] = {"tasks": [], "events": []}
    for group, kind in (("tasks", "task"), ("events", "event")):
        for entry in raw[group]:
            clean, flags = _screened(entry)
            cleaned[group].append(clean)
            if flags:
                flagged[f"{kind}:{entry['id']}"] = flags
    wishes = [screen_text(text, max_len=LIMITS["title"]) for text in raw["preferences"]]
    flagged |= {f"preference:{n}": list(w.flags) for n, w in enumerate(wishes) if w.flags}
    return BriefingInputs.model_validate(
        {
            "date": day,
            "tz": tz,
            "preferences": [w.text for w in wishes],
            "flags": flagged,
            **cleaned,
        }
    )


def _verdicts(review: Review | None) -> dict[str, Verdict] | None:
    if review is None:
        return None
    return {key: Verdict(cast(Judgement, said), why) for key, (said, why) in review.items()}


def _flagged(state: BriefingState) -> set[str]:
    return flagged_keys(
        Briefing.model_validate(state["draft"]), BriefingInputs.model_validate(state["inputs"])
    )


def to_settle(state: BriefingState) -> list[str]:
    """The entries the adversary must look at; none when a reviewer failed."""
    verifier, critic = _verdicts(state["verifier"]), _verdicts(state["critic"])
    if verifier is None or critic is None:
        return []
    return disputed(list(verifier), verifier, critic, _flagged(state))


def build_graph(deps: GraphDeps) -> StateGraph[BriefingState]:
    @asynccontextmanager
    async def step(state: BriefingState, name: str) -> AsyncIterator[tuple[Span, StepResult]]:
        result = StepResult()
        run_id = uuid.UUID(state["run_id"])
        async with traced_step(deps.runs, run_id, name, tracer=deps.tracer, result=result) as span:
            yield span, result

    async def ask(
        state: BriefingState,
        role: AgentRole,
        messages: tuple[str, str],
        schema: dict[str, Any],
        span: Span,
        result: StepResult,
    ) -> LlmReply:
        """One agent call, counted against the run's limits."""
        system, user = messages
        result.detail["agent"] = role
        set_attrs(span, llm_role=role)
        reply = await limited_call(
            deps.runs,
            uuid.UUID(state["run_id"]),
            deps.limits,
            lambda: deps.agents[role].complete(system=system, user=user, json_schema=schema),
        )
        usage = reply.usage
        result.detail.update(
            model=reply.model,
            attempts=reply.attempts,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cost_usd=float(usage.cost_usd or Decimal(0)),
        )
        set_attrs(
            span,
            llm_model=reply.model,
            llm_attempts=reply.attempts,
            llm_input_tokens=usage.input_tokens,
            llm_output_tokens=usage.output_tokens,
            llm_cost_usd=usage.cost_usd,
        )
        return reply

    async def load_inputs(state: BriefingState) -> BriefingState:
        async with step(state, "load_inputs") as (span, result):
            tasks = await deps.load_tasks()
            preferences = await deps.load_preferences()
            events: list[CalendarEvent] = []
            degraded: list[str] = []
            try:
                events = await deps.calendar.events_for_day(
                    date.fromisoformat(state["run_date"]), ZoneInfo(state["tz"])
                )
            except (CalendarScopeError, CalendarAuthError):
                raise  # will not fix itself: fail the run
            except CalendarError:
                degraded = ["calendar"]
                result.detail["calendar"] = "unavailable"
            # Written even when False, so a resumed run clears what an earlier try left.
            await deps.runs.mark_degraded(uuid.UUID(state["run_id"]), bool(degraded))
            set_attrs(span, items_count=len(tasks) + len(events), degraded_count=len(degraded))
            result.detail.update(tasks=len(tasks), events=len(events), preferences=len(preferences))
            raw = {
                "tasks": [t.model_dump(mode="json") for t in tasks],
                "events": [_event_data(e) for e in events],
                "preferences": preferences,
            }
            return {"raw": raw, "degraded": degraded}

    async def screen(state: BriefingState) -> BriefingState:
        async with step(state, "screen") as (span, result):
            inputs = screen_inputs(state["raw"], state["run_date"], state["tz"])
            set_attrs(span, flags_count=len(inputs.flags))
            result.detail["flagged"] = len(inputs.flags)
            return {"inputs": inputs.model_dump(mode="json")}

    async def plan(state: BriefingState) -> BriefingState:
        async with step(state, "plan") as (span, result):
            attempt = state["attempts"] + 1
            result.detail["attempt"] = attempt
            messages = planner_messages(
                BriefingInputs.model_validate(state["inputs"]),
                degraded=state["degraded"],
                previous_reply=state.get("reply", ""),
                problems=state["problems"],
            )
            reply = await ask(state, "planner", messages, BRIEFING_JSON_SCHEMA, span, result)
            return {"reply": reply.text, "attempts": attempt}

    async def review(
        state: BriefingState, name: str, role: ReviewRole, keys: list[str] | None = None
    ) -> Review | None:
        """One reviewer's verdicts, or None when it failed. Budget errors still end the run."""
        briefing = Briefing.model_validate(state["draft"])
        inputs = BriefingInputs.model_validate(state["inputs"])
        asked = entry_keys(briefing) if keys is None else keys
        messages = review_messages(role, briefing, inputs, keys=keys, degraded=state["degraded"])
        try:
            async with step(state, name) as (span, result):
                reply = await ask(state, role, messages, review_schema(role), span, result)
                verdicts = parse_verdicts(reply.text, asked, role)
                if verdicts is None:
                    result.status = "error"
                    result.detail["error"] = "unusable_reply"
                    return None
                counts = Counter(verdict.judgement for verdict in verdicts.values())
                result.detail.update({str(said): count for said, count in counts.items()})
                return {key: [v.judgement, v.category] for key, v in verdicts.items()}
        except LlmError:
            return None

    async def verify(state: BriefingState) -> BriefingState:
        return {"verifier": await review(state, "verify", "verifier")}

    async def critique(state: BriefingState) -> BriefingState:
        return {"critic": await review(state, "critique", "critic")}

    async def gather(state: BriefingState) -> BriefingState:
        return {}  # waits for both reviewers, so the next edge sees both

    async def challenge(state: BriefingState) -> BriefingState:
        return {"adversary": await review(state, "challenge", "adversary", to_settle(state))}

    async def decide(state: BriefingState) -> BriefingState:
        async with step(state, "decide") as (span, result):
            decision = decide_outcome(
                entry_keys(Briefing.model_validate(state["draft"])),
                _verdicts(state["verifier"]),
                _verdicts(state["critic"]),
                _verdicts(state["adversary"]),
                flagged=_flagged(state),
                can_repair=state["attempts"] < MAX_ATTEMPTS,
                objections=state.get("objections", []),
            )
            set_attrs(span, problems_count=len(decision.codes))
            result.detail.update(outcome=decision.outcome, problems=",".join(decision.codes))
            result.detail["dropped"] = len(decision.dropped)
            return {
                "verdict": decision.outcome,
                "problems": list(decision.codes),
                "objections": list(decision.objections),
                "dropped": list(decision.dropped),
            }

    async def validate(state: BriefingState) -> BriefingState:
        async with step(state, "validate") as (span, result):
            parsed = parse_reply(state["reply"])
            if isinstance(parsed, str):
                draft, problems = None, [parsed]
            else:
                plan, inputs = parsed.briefing, BriefingInputs.model_validate(state["inputs"])
                plan.proposals, left_out = good_proposals(parsed.proposals, inputs)
                result.detail["left_out"] = ",".join(left_out)
                draft = plan.model_dump(mode="json")
                problems = find_problems(plan, inputs)
            set_attrs(span, problems_count=len(problems))
            result.detail["problems"] = ",".join(problems)
            fresh: BriefingState = {"verifier": None, "critic": None, "adversary": {}}
            return {**fresh, "draft": draft, "problems": problems}

    async def persist(state: BriefingState) -> BriefingState:
        async with step(state, "persist") as (span, result):
            briefing = Briefing.model_validate(state["draft"])
            briefing.proposals = [
                p for n, p in enumerate(briefing.proposals) if n not in state["dropped"]
            ]
            inputs = BriefingInputs.model_validate(state["inputs"])
            status: BriefingStatus = "published" if state["verdict"] == "allow" else "needs_review"
            await deps.store.save(
                uuid.UUID(state["run_id"]), briefing, inputs, status, state["problems"]
            )
            set_attrs(span, items_count=len(briefing.items))
            result.detail.update(
                items=len(briefing.items),
                blocks=len(briefing.blocks),
                proposals=len(briefing.proposals),
            )
            return {"outcome": "saved"}

    async def fail(state: BriefingState) -> BriefingState:
        async with step(state, "fail"):
            code = "blocked" if state.get("verdict") == "block" else "validation_failed"
            return {"outcome": "failed", "error_code": code}

    def after_validate(state: BriefingState) -> list[str]:
        if not state["problems"]:
            return ["verify", "critique"]
        return ["plan" if state["attempts"] < MAX_ATTEMPTS else "fail"]

    def after_reviews(state: BriefingState) -> str:
        return "challenge" if to_settle(state) else "decide"

    def after_decide(state: BriefingState) -> str:
        return {"repair": "plan", "block": "fail"}.get(state["verdict"], "persist")

    builder = StateGraph(BriefingState)
    for node in (
        load_inputs,
        screen,
        plan,
        validate,
        verify,
        critique,
        gather,
        challenge,
        decide,
        persist,
        fail,
    ):
        builder.add_node(node.__name__, node)
    builder.add_edge(START, "load_inputs")
    builder.add_edge("load_inputs", "screen")
    builder.add_edge("screen", "plan")
    builder.add_edge("plan", "validate")
    builder.add_conditional_edges(
        "validate", after_validate, ["verify", "critique", "plan", "fail"]
    )
    builder.add_edge(["verify", "critique"], "gather")
    builder.add_conditional_edges("gather", after_reviews, ["challenge", "decide"])
    builder.add_edge("challenge", "decide")
    builder.add_conditional_edges("decide", after_decide, ["persist", "plan", "fail"])
    builder.add_edge("persist", END)
    builder.add_edge("fail", END)
    return builder
