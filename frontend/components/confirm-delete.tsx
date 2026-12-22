"use client";

import { useState } from "react";

type Props = { name: string; question: string; busy: boolean; onDelete: () => void };

/** A delete button that asks before it deletes. */
export function ConfirmDelete({ name, question, busy, onDelete }: Props) {
  const [asking, setAsking] = useState(false);
  const [kept, setKept] = useState(false); // focus returns to the button
  if (!asking) {
    return (
      <button
        type="button"
        className="button-quiet"
        autoFocus={kept}
        aria-label={`Delete ${name}`}
        onClick={() => setAsking(true)}
      >
        Delete
      </button>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span>{question}</span>
      <button type="button" className="button" disabled={busy} onClick={onDelete}>
        Delete
      </button>
      <button
        type="button"
        className="button-quiet"
        autoFocus // a second Enter must not delete
        onClick={() => {
          setKept(true);
          setAsking(false);
        }}
      >
        Keep
      </button>
    </div>
  );
}
