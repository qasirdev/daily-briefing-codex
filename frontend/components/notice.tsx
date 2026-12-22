import type { ReactNode } from "react";
import type { Failure } from "@/lib/api";
import { failureText } from "@/lib/words";

export function Loading() {
  return (
    <p role="status" className="text-slate">
      Loading…
    </p>
  );
}

/** Something the person should know before reading on. */
export function Notice({ children, urgent = false }: { children: ReactNode; urgent?: boolean }) {
  return (
    <div
      role={urgent ? "alert" : undefined}
      className={`bg-sheet border-l-6 px-4 py-3 ${urgent ? "border-brick" : "border-marigold"}`}
    >
      {children}
    </div>
  );
}

export function Failed({ failure, onRetry }: { failure: Failure; onRetry: () => void }) {
  return (
    <Notice urgent>
      <p>{failureText(failure)}</p>
      <button type="button" className="button-quiet mt-3" onClick={onRetry}>
        Try again
      </button>
    </Notice>
  );
}
