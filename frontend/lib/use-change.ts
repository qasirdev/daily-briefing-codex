"use client";

import { useRef, useState } from "react";
import { ApiError, send } from "./api";
import { useSession } from "./session";
import { problemText } from "./words";

/** Sends one change at a time, then calls `after`, whether or not the change worked. */
export function useChange(after: () => void) {
  const { signedOut } = useSession();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

  async function change(...request: Parameters<typeof send>): Promise<boolean> {
    if (running.current) return false; // a double click must not send it twice
    running.current = true;
    setBusy(true);
    setProblem("");
    try {
      await send(...request);
      return true;
    } catch (error) {
      const known = error instanceof ApiError ? error : new ApiError("unexpected");
      if (known.failure === "signed_out") signedOut();
      else setProblem(problemText(known));
      return false;
    } finally {
      after();
      running.current = false;
      setBusy(false);
    }
  }
  return { change, busy, problem };
}
