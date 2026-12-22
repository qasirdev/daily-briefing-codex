/** What the server's codes mean to the person reading them. */
import type { ApiError, Failure } from "./api";
import type { Briefing, Concern, RunSummary } from "./schema";

const FAILURES: Record<Exclude<Failure, "signed_out">, string> = {
  not_found: "There is nothing here. It may have been deleted.",
  conflict: "This changed since you opened it. Check what it says now.",
  bad_input: "Some of what you entered cannot be saved.",
  unavailable: "The server or its database is not answering. Check that both are running.",
  unexpected: "The server sent something this page cannot show. Check the server’s log.",
};

export function failureText(failure: Failure): string {
  return failure === "signed_out" ? "You are signed out." : FAILURES[failure];
}

const CONFLICTS: Record<string, string> = {
  preferences_full: "The list is full. Delete one to make room.",
};
const FIELDS: Record<string, string> = { due_date: "due date" };

/** Why a change did not work, in as much detail as the server gave. */
export function problemText({ failure, fields, code }: ApiError): string {
  if (failure === "bad_input" && fields.length > 0) {
    return `Check the ${fields.map((field) => FIELDS[field] ?? field).join(", ")}.`;
  }
  return CONFLICTS[code] ?? failureText(failure);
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
  if (run.verdict === "escalate") return "Held by the reviewers"; // also true after the owner decides
  return "Published";
}

export function runError(code: string | null): string {
  if (!code) return "";
  return RUN_ERRORS[code] ?? `It stopped on an error the server calls ${code}.`;
}

const CONCERNS: Record<string, string> = {
  unsupported_claim: "it may say something its sources do not.",
  wrong_label: "it may be an opinion shown as a fact.",
  missing_important: "it may leave out something important.",
  impractical_plan: "it may not work in practice.",
  injection_followed: "it may follow a request hidden in a task or meeting.",
  harmful_advice: "it may be harmful advice.",
  unapproved_action: "it may claim that something was done for you.",
  private_data: "it may show private details.",
  unsure: "the reviewers could not tell whether it is right.",
};

const REVIEWERS: Record<string, string> = {
  verifier: "The accuracy reviewer did not finish, so nobody has checked that part.",
  critic: "The safety reviewer did not finish, so nobody has checked that part.",
  adversary: "The reviewers disagreed, and the one who settles it did not finish.",
};

/** A concern in plain English, naming the entry it is about. */
export function concernText({ category, entry }: Concern, briefing: Briefing): string {
  if (category === "reviewer_failed") return REVIEWERS[entry] ?? "A reviewer did not finish.";
  const [kind, position] = entry.split(":");
  const item = briefing.items.find((one) => kind === "item" && one.position === Number(position));
  // Blocks arrive in time order, so their place in the list is not their number.
  const block = briefing.blocks.find(
    (one) => kind === "block" && one.position === Number(position),
  );
  const about = item
    ? `“${item.text}”`
    : block
      ? `Focus time for “${block.task.title}”`
      : "The whole plan";
  return `${about}: ${CONCERNS[category] ?? "a reviewer raised another concern."}`;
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
