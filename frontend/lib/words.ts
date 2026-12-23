/** What the server's codes mean to the person reading them. */
import type { Failure } from "./api";
import type { RunSummary } from "./schema";

const FAILURES: Record<Exclude<Failure, "signed_out">, string> = {
  not_found: "There is nothing here. It may have been deleted.",
  bad_input: "Some of what you entered cannot be saved.",
  unavailable: "The server or its database is not answering. Check that both are running.",
  unexpected: "The server sent something this page cannot show. Check the server’s log.",
};

export function failureText(failure: Failure): string {
  return failure === "signed_out" ? "You are signed out." : FAILURES[failure];
}

const RUN_ERRORS: Record<string, string> = {
  validation_failed: "Every draft had mistakes, such as a task that does not exist.",
  blocked: "The reviewers found something unsafe that two rewrites did not fix.",
  budget_calls: "It reached its limit of model calls.",
  budget_cost: "It reached its cost limit.",
  run_timeout: "It ran out of time.",
  nothing_to_resume: "It stopped before saving anything it could resume from.",
};

export function runOutcome(run: Pick<RunSummary, "status" | "verdict">): string {
  if (run.status === "in_progress") return "Running, or stopped before it finished";
  if (run.verdict === "block") return "Blocked by the reviewers";
  if (run.status === "failed") return "Failed";
  if (run.verdict === "escalate") return "Held for your review";
  return "Published";
}

export function runError(code: string | null): string {
  if (!code) return "";
  return RUN_ERRORS[code] ?? `It stopped on an error the server calls ${code}.`;
}

const STEPS: Record<string, string> = {
  load_inputs: "Read tasks and calendar",
  screen: "Screen their text",
  plan: "Write the plan",
  validate: "Check the plan",
  verify: "Is it correct?",
  critique: "Is it safe?",
  challenge: "Settle what the reviewers dispute",
  decide: "Publish, hold or rewrite",
  persist: "Save the briefing",
  fail: "Give up",
};

export function stepName(name: string): string {
  return STEPS[name] ?? name.replaceAll("_", " ");
}

export const PRIORITIES: Record<number, string> = { 1: "High", 2: "Normal", 3: "Low" };
