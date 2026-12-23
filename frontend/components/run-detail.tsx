"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { runView, type RunView } from "@/lib/schema";
import { browserZone, clock, dollars, longDay, seconds } from "@/lib/time";
import { useLoad } from "@/lib/use-load";
import { runError, runOutcome, stepName } from "@/lib/words";
import { Failed, Loading, Notice } from "./notice";

const STEP_RESULTS = {
  ok: "Done",
  error: "Failed",
  timeout: "Ran out of time",
  unknown: "Not known",
};

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-slate text-base">{name}</dt>
      <dd className="font-bold break-words tabular-nums">{children}</dd>
    </div>
  );
}

/** What the step recorded about itself: counts, codes and model names, never briefing text. */
function detailText(detail: Record<string, unknown>): string {
  return Object.entries(detail)
    .filter(([, value]) => ["string", "number", "boolean"].includes(typeof value) && value !== "")
    .map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`)
    .join(", ");
}

function Run({ run }: { run: RunView }) {
  const tz = browserZone();
  const count = new Intl.NumberFormat("en-GB");
  return (
    <>
      <h1>Run for {longDay(run.run_date)}</h1>
      {run.error_code && (
        <div className="mt-5">
          <Notice urgent>{runError(run.error_code)}</Notice>
        </div>
      )}
      {run.degraded && (
        <div className="mt-5">
          <Notice>It could not read the calendar, so it planned from tasks alone.</Notice>
        </div>
      )}
      <dl className="mt-8 grid max-w-4xl grid-cols-2 gap-x-8 gap-y-5 sm:grid-cols-3">
        <Fact name="Outcome">{runOutcome(run)}</Fact>
        <Fact name="Started">{clock(run.started_at, tz)}</Fact>
        <Fact name="Took">
          {run.finished_at ? seconds(run.started_at, run.finished_at) : "Not finished"}
        </Fact>
        <Fact name="Cost">{dollars(run.cost_usd)}</Fact>
        <Fact name="Tokens">
          {count.format(run.input_tokens)} in, {count.format(run.output_tokens)} out
        </Fact>
        <Fact name="Model calls">{run.llm_calls}</Fact>
        <Fact name="Models">{run.models ?? "None used"}</Fact>
        <Fact name="Instructions">{run.prompt_version ?? "Not recorded"}</Fact>
      </dl>
      <h2 className="mt-12">Steps</h2>
      {run.steps.length === 0 && <p className="mt-2">No step finished.</p>}
      <ol className="border-line mt-3 max-w-4xl border-l-2">
        {run.steps.map((step) => (
          <li key={step.id} className="py-3 pl-5">
            <p className="flex flex-wrap justify-between gap-x-6">
              <span className="font-bold">{stepName(step.name)}</span>
              <span className={step.status === "ok" ? "text-slate" : "text-brick font-bold"}>
                {STEP_RESULTS[step.status]} in {seconds(step.started_at, step.finished_at)}
              </span>
            </p>
            <p className="text-slate text-base break-words">{detailText(step.detail)}</p>
          </li>
        ))}
      </ol>
      <p className="mt-8">
        <Link href={`/?day=${run.run_date}`}>See that day’s briefing</Link>
      </p>
    </>
  );
}

export function RunDetail({ id }: { id: string }) {
  const { data, failure, reload } = useLoad(`/api/runs/${encodeURIComponent(id)}`, runView);
  return (
    <>
      <p className="mb-4">
        <Link href="/runs/">All runs</Link>
      </p>
      {failure && <Failed failure={failure} onRetry={reload} />}
      {!data && !failure && <Loading />}
      {data && <Run run={data} />}
    </>
  );
}
