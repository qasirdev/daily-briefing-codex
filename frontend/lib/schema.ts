/** The API's replies (specs/006-json-api.md). Everything is checked before it is shown. */
import { z } from "zod";

const time = z.iso.datetime({ offset: true });
const cost = z.coerce.number().min(0);

const source = z.object({
  kind: z.enum(["task", "event"]),
  id: z.string(),
  title: z.string(),
  starts_at: time.nullable(),
  ends_at: time.nullable(),
});

const item = z.object({
  position: z.number(),
  text: z.string(),
  label: z.enum(["observed", "suggested"]),
  priority: z.number(),
  sources: z.array(source),
  useful: z.boolean().nullable(),
});

const block = z.object({
  position: z.number(),
  starts_at: time,
  ends_at: time,
  task: source,
  text: z.string(),
});

const proposal = z.object({
  id: z.guid(),
  kind: z.enum(["create_task", "change_task", "finish_task", "remember"]),
  task: source.nullable(),
  text: z.string().nullable(),
  due_date: z.iso.date().nullable(),
  priority: z.number().nullable(),
  reason: z.string(),
  sources: z.array(source),
  status: z.enum(["proposed", "applied", "rejected", "undone"]),
  decided_at: time.nullable(),
});

const briefing = z.object({
  run_id: z.guid(),
  created_at: time,
  status: z.enum(["published", "needs_review", "discarded"]),
  degraded: z.boolean(),
  concerns: z.array(z.object({ category: z.string(), entry: z.string() })),
  items: z.array(item),
  blocks: z.array(block),
  proposals: z.array(proposal),
});

const runSummary = z.object({
  id: z.guid(),
  run_date: z.iso.date(),
  status: z.enum(["in_progress", "succeeded", "failed"]),
  verdict: z.enum(["allow", "escalate", "block"]).nullable(),
  error_code: z.string().nullable(),
  cost_usd: cost,
  llm_calls: z.number(),
  started_at: time,
  finished_at: time.nullable(),
});

const step = z.object({
  id: z.number(),
  name: z.string(),
  status: z.enum(["ok", "error", "timeout", "unknown"]),
  started_at: time,
  finished_at: time,
  detail: z.record(z.string(), z.unknown()),
});

export const dayView = z.object({
  day: z.iso.date(),
  tz: z.string(),
  next_run: time,
  briefing: briefing.nullable(),
  run: runSummary.nullable(),
});

export const runPage = z.object({ runs: z.array(runSummary), next: z.guid().nullable() });

export const runView = runSummary.extend({
  models: z.string().nullable(),
  prompt_version: z.string().nullable(),
  input_tokens: z.number(),
  output_tokens: z.number(),
  degraded: z.boolean(),
  steps: z.array(step),
});

export const task = z.object({
  id: z.guid(),
  title: z.string(),
  notes: z.string().nullable(),
  due_date: z.iso.date().nullable(),
  priority: z.number(),
  status: z.enum(["open", "done"]),
});

export const taskList = z.array(task);
export const preferenceList = z.array(z.object({ id: z.guid(), text: z.string() }));

export type Source = z.infer<typeof source>;
export type Item = z.infer<typeof item>;
export type Concern = Briefing["concerns"][number];
export type Proposal = z.infer<typeof proposal>;
export type Block = z.infer<typeof block>;
export type Briefing = z.infer<typeof briefing>;
export type DayView = z.infer<typeof dayView>;
export type RunSummary = z.infer<typeof runSummary>;
export type RunView = z.infer<typeof runView>;
export type Task = z.infer<typeof task>;
