"use client";

import type { FormEvent } from "react";
import { preferenceList } from "@/lib/schema";
import { useChange } from "@/lib/use-change";
import { useLoad } from "@/lib/use-load";
import { ConfirmDelete } from "./confirm-delete";
import { Failed, Loading, Notice } from "./notice";

const URL = "/api/preferences";

export function Preferences() {
  const { data: preferences, failure, reload } = useLoad(URL, preferenceList);
  const { change, busy, problem } = useChange(reload);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const text = String(new FormData(form).get("text") ?? "").trim();
    if (await change("POST", URL, { text })) form.reset();
  }

  return (
    <div className="max-w-4xl">
      <h1>Preferences</h1>
      <p className="text-slate mt-3 max-w-prose">
        Every plan reads these lines. This list is all it remembers about you.
      </p>
      <form onSubmit={add} className="mt-8 flex flex-wrap items-end gap-3">
        <label className="grid min-w-0 flex-1 basis-72 gap-1">
          <span className="font-bold">New preference</span>
          <input
            name="text"
            required
            maxLength={200}
            placeholder="For example: no focus work after 16:00"
            className="field"
          />
        </label>
        <button type="submit" className="button" disabled={busy}>
          Add preference
        </button>
      </form>
      <div className="mt-6 grid gap-3 empty:hidden">
        {problem && <Notice urgent>{problem}</Notice>}
        {failure && <Failed failure={failure} onRetry={reload} />}
      </div>
      {!preferences && !failure && <Loading />}
      {preferences?.length === 0 && <p className="mt-6">No preferences yet. Add one above.</p>}
      <ul className="divide-line mt-4 divide-y">
        {preferences?.map(({ id, text }) => (
          <li key={id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-4">
            <span className="min-w-0 flex-1 basis-72 break-words">{text}</span>
            <ConfirmDelete
              name={text}
              question="Delete this preference?"
              busy={busy}
              onDelete={() => void change("DELETE", `${URL}/${id}`)}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}
