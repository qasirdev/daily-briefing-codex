/** A stand-in for the server, and invented data. Only tests import this. */
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";
import { SessionContext } from "./session";

export const TZ = "Europe/London";
export const DAY = "2026-07-14"; // summer time, so London is not UTC
export const RUN = "00000000-0000-4000-8000-000000000001";
export const TASK = "00000000-0000-4000-8000-000000000002";

const event = (id: string, title: string, starts_at: string, ends_at: string) => ({
  kind: "event",
  id,
  title,
  starts_at,
  ends_at,
});
const report = { kind: "task", id: TASK, title: "Write report", starts_at: null, ends_at: null };

export const run = {
  id: RUN,
  run_date: DAY,
  status: "succeeded",
  verdict: null,
  error_code: null,
  cost_usd: "0.041200",
  llm_calls: 2,
  started_at: "2026-07-14T08:00:00Z",
  finished_at: "2026-07-14T08:00:12.500Z",
};

export const proposal = {
  id: "00000000-0000-4000-8000-000000000004",
  kind: "create_task",
  task: null as typeof report | null,
  text: "Share the report" as string | null,
  due_date: "2026-07-15" as string | null,
  priority: 1 as number | null,
  reason: "The report needs readers",
  sources: [report],
  status: "proposed",
  decided_at: null as string | null,
};

export const briefing = {
  run_id: RUN,
  created_at: "2026-07-14T08:00:12Z",
  status: "published",
  degraded: false,
  concerns: [] as { category: string; entry: string }[],
  items: [
    {
      position: 0,
      text: "Standup is at 09:30",
      label: "observed",
      useful: null as boolean | null,
      priority: 1,
      sources: [event("e1", "Standup", "2026-07-14T08:30:00Z", "2026-07-14T09:00:00Z")],
    },
    {
      position: 1,
      text: "Finish the report first",
      label: "suggested",
      useful: null as boolean | null,
      priority: 2,
      sources: [report],
    },
  ],
  blocks: [
    {
      position: 0,
      starts_at: "2026-07-14T09:00:00Z",
      ends_at: "2026-07-14T10:30:00Z",
      task: report,
      text: "Draft the summary",
    },
  ],
  proposals: [] as (typeof proposal)[],
};

export const day = { day: DAY, tz: TZ, next_run: "2026-07-15T08:00:00Z", briefing, run };

export const task = {
  id: TASK,
  title: "Write report",
  notes: null,
  due_date: "2026-07-20",
  priority: 1,
  status: "open",
};

export type Reply = { status?: number; body?: unknown };

/** Answers `fetch` from a table of "METHOD /path"; a function can change its answer. */
export function serve(replies: Record<string, Reply | (() => Reply)>) {
  const calls: { request: string; body: unknown }[] = [];
  const fetch = vi.fn(async (path: string, init: RequestInit) => {
    const request = `${init.method} ${path}`;
    calls.push({ request, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const found = replies[request];
    if (!found) throw new Error(`no reply for ${request}`);
    const { status = 200, body } = typeof found === "function" ? found() : found;
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  });
  vi.stubGlobal("fetch", fetch);
  return calls;
}

export function show(element: ReactElement) {
  const signedOut = vi.fn();
  render(<SessionContext value={{ signedOut }}>{element}</SessionContext>);
  return { signedOut };
}
