"use client";

import { useState } from "react";
import { ApiError, send } from "@/lib/api";
import type { Briefing } from "@/lib/schema";
import { useSession } from "@/lib/session";
import { concernText, failureText } from "@/lib/words";

type Props = {
  briefing: Briefing;
  /** Whether the owner knows that this is the text on the page now. */
  seen: boolean;
  onDecided: (problem: string) => void;
};

/** Why the reviewers held this briefing, and the owner's decision about it. */
export function Held({ briefing, seen, onDecided }: Props) {
  const { signedOut } = useSession();
  const [busy, setBusy] = useState(false);

  async function decide(decision: "publish" | "discard") {
    setBusy(true);
    let problem = "";
    try {
      // The run, not the day: the decision is about the text on this page.
      await send("POST", `/api/briefing/${briefing.run_id}/review`, { decision });
    } catch (error) {
      const failure = error instanceof ApiError ? error.failure : "unexpected";
      if (failure === "signed_out") return signedOut();
      problem = failureText(failure === "not_found" ? "conflict" : failure);
    }
    setBusy(false);
    onDecided(problem);
  }

  return (
    <section aria-labelledby="held-heading" className="border-brick bg-sheet border-l-6 px-5 py-4">
      <h2 id="held-heading">Held for your review</h2>
      <p className="mt-1">Do not rely on this briefing until you have checked it.</p>
      <ul className="mt-3 grid list-disc gap-1 pl-5 break-words">
        {briefing.concerns.map((concern) => (
          <li key={`${concern.category}:${concern.entry}`}>{concernText(concern, briefing)}</li>
        ))}
      </ul>
      {seen && (
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={() => decide("publish")}
          >
            Publish
          </button>
          <button
            type="button"
            className="button-quiet"
            disabled={busy}
            onClick={() => decide("discard")}
          >
            Discard
          </button>
        </div>
      )}
    </section>
  );
}
