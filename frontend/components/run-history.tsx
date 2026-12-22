"use client";

import Link from "next/link";
import { useState } from "react";
import { runPage } from "@/lib/schema";
import { browserZone, clock, dollars, shortDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";
import { runOutcome } from "@/lib/words";
import { Failed, Loading } from "./notice";

export function RunHistory() {
  // The pages opened so far, by the id each one starts after; the last is the one shown.
  const [cursors, setCursors] = useState<string[]>([]);
  const before = cursors.at(-1);
  const { data, failure, reload } = useLoad(
    before ? `/api/runs?before=${before}` : "/api/runs",
    runPage,
  );
  const tz = browserZone();
  const next = data?.next;

  return (
    <>
      <h1>Runs</h1>
      <p className="text-slate mt-3 max-w-prose">
        Each run reads your tasks and calendar once and writes one briefing. Costs are what the
        model provider reported.
      </p>
      <div className="mt-8">
        {failure && <Failed failure={failure} onRetry={reload} />}
        {!data && !failure && <Loading />}
        {data?.runs.length === 0 && (
          <p>
            Nothing has run yet. Run <code>make run</code> to write the first briefing.
          </p>
        )}
        {data && data.runs.length > 0 && (
          <table className="w-full max-w-4xl text-left">
            <caption className="sr-only">Runs, newest first</caption>
            <thead className="border-ink border-b-2">
              <tr>
                <th className="py-2 pr-4">Briefing for</th>
                <th className="py-2 pr-4">Outcome</th>
                <th className="hidden py-2 pr-4 sm:table-cell">Started</th>
                <th className="hidden py-2 pr-4 text-right sm:table-cell">Model calls</th>
                <th className="py-2 text-right">Cost</th>
              </tr>
            </thead>
            <tbody className="divide-line divide-y">
              {data.runs.map((run) => (
                <tr key={run.id}>
                  <td className="py-3 pr-4">
                    <Link href={`/runs/?id=${run.id}`}>{shortDay(run.run_date)}</Link>
                  </td>
                  <td className={`py-3 pr-4 ${run.status === "failed" ? "text-brick" : ""}`}>
                    {runOutcome(run)}
                  </td>
                  <td className="hidden py-3 pr-4 tabular-nums sm:table-cell">
                    {clock(run.started_at, tz)}
                  </td>
                  <td className="hidden py-3 pr-4 text-right tabular-nums sm:table-cell">
                    {run.llm_calls}
                  </td>
                  <td className="py-3 text-right tabular-nums">{dollars(run.cost_usd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="mt-6 flex gap-3">
        {cursors.length > 0 && (
          <button
            type="button"
            className="button-quiet"
            onClick={() => setCursors(cursors.slice(0, -1))}
          >
            Newer runs
          </button>
        )}
        {next && (
          <button
            type="button"
            className="button-quiet"
            onClick={() => setCursors([...cursors, next])}
          >
            Older runs
          </button>
        )}
      </div>
    </>
  );
}
