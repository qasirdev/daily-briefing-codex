"use client";

import type { Briefing, Proposal } from "@/lib/schema";
import { useChange } from "@/lib/use-change";
import { proposalText, sourceText } from "@/lib/words";
import { Notice } from "./notice";

const UNDO_FOR = 24 * 60 * 60 * 1000;
const DECIDED = { applied: "Done", rejected: "Rejected", undone: "Undone" };

type Props = {
  briefing: Briefing;
  tz: string;
  now: Date;
  isToday: boolean;
  onChanged: () => void;
};

function stateText({ status }: Proposal, briefing: Briefing, isToday: boolean): string {
  if (status !== "proposed") return DECIDED[status];
  if (briefing.status === "discarded") return "Dropped with the briefing";
  if (!isToday) return "Not decided in time";
  return briefing.status === "needs_review" ? "Publish the briefing to decide" : "";
}

/** Suggested actions. Nothing happens until the owner presses Approve (spec 013). */
export function Proposals({ briefing, tz, now, isToday, onChanged }: Props) {
  const { change, busy, problem } = useChange(onChanged);
  const notice = problem && <Notice urgent>{problem}</Notice>;
  if (briefing.proposals.length === 0) {
    // The answer to a card whose briefing was replaced in the meantime.
    return notice ? <div className="mt-12">{notice}</div> : null;
  }
  return (
    <section aria-labelledby="proposals-heading" className="mt-12">
      <h2 id="proposals-heading">Suggested actions</h2>
      <p className="text-slate mt-1">Nothing changes until you approve it.</p>
      <div className="mt-3 empty:hidden">{notice}</div>
      <ul className="mt-4 grid gap-5">
        {briefing.proposals.map((proposal) => {
          const text = proposalText(proposal);
          const state = stateText(proposal, briefing, isToday);
          const decided = proposal.decided_at ? Date.parse(proposal.decided_at) : 0;
          const answers =
            proposal.status === "applied" && now.getTime() - decided <= UNDO_FOR
              ? ["Undo"]
              : proposal.status === "proposed" && !state
                ? ["Approve", "Reject"]
                : [];
          return (
            <li
              key={proposal.id}
              className={`bg-sheet border-l-4 px-4 py-3 ${proposal.status === "applied" ? "border-harbour" : "border-ochre border-dashed"}`}
            >
              <p className="max-w-prose text-lg leading-snug font-bold break-words">{text}</p>
              <p className="mt-1 max-w-prose break-words">{proposal.reason}</p>
              <p className="text-slate mt-1 text-base break-words">
                Based on {proposal.sources.map((source) => sourceText(source, tz)).join(", ")}
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <p role="status" className="font-bold empty:hidden">
                  {state}
                </p>
                {answers.map((answer) => (
                  <button
                    key={answer}
                    type="button"
                    className={answer === "Approve" ? "button" : "button-quiet"}
                    aria-label={`${answer}: ${text}`}
                    disabled={busy}
                    onClick={() =>
                      void change("POST", `/api/proposals/${proposal.id}/${answer.toLowerCase()}`)
                    }
                  >
                    {answer}
                  </button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
