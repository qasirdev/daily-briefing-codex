"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { dayView, type DayView } from "@/lib/schema";
import { addDays, clock, dayAndClock, dayOf, longDay } from "@/lib/time";
import { useLoad } from "@/lib/use-load";
import { runError } from "@/lib/words";
import { BriefingItems } from "./briefing-items";
import { DayStrip } from "./day-strip";
import { Held } from "./held";
import { Failed, Loading, Notice } from "./notice";
import { Proposals } from "./proposals";

const MINUTE = 60_000;

/** The time, each minute while the page is seen. `refresh` runs with it, so that a page left open
 * moves on to a new briefing and a new day. */
function useNow(refresh: () => void): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => {
      if (document.hidden) return;
      setNow(new Date());
      refresh();
    };
    const timer = setInterval(tick, MINUTE);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [refresh]);
  return now;
}

function NoBriefing({ view, isToday }: { view: DayView; isToday: boolean }) {
  const run = view.run;
  if (run?.status === "in_progress") {
    return (
      <Notice>
        A run started at {clock(run.started_at, view.tz)} and has not finished.{" "}
        <Link href={`/runs/?id=${run.id}`}>See the run</Link>
      </Notice>
    );
  }
  if (run?.status === "failed") {
    return (
      <Notice urgent>
        No briefing was saved. {runError(run.error_code)}{" "}
        <Link href={`/runs/?id=${run.id}`}>See the run</Link>
      </Notice>
    );
  }
  return (
    <p>
      There is no briefing for this day.
      {isToday && (
        <>
          {" "}
          The next one is due on {dayAndClock(view.next_run, view.tz)}. To write one now, run{" "}
          <code>make run</code>.
        </>
      )}
    </p>
  );
}

type WrittenProps = {
  view: DayView;
  now: Date;
  isToday: boolean;
  problem: string;
  replaced: boolean;
  onSeen: () => void;
  onChanged: () => void;
  onDecided: (problem: string) => void;
};

function Written(props: WrittenProps) {
  const { view, now, isToday, problem, replaced, onSeen, onChanged, onDecided } = props;
  const briefing = view.briefing;
  if (!briefing) return null;
  return (
    <>
      <div className="grid gap-3">
        {problem && <Notice urgent>{problem}</Notice>}
        {replaced && (
          <Notice urgent>
            A newer briefing has replaced the one you were reading.{" "}
            <button type="button" className="button-quiet" onClick={onSeen}>
              Got it
            </button>
          </Notice>
        )}
        {briefing.status === "needs_review" && (
          <Held briefing={briefing} seen={!replaced} onDecided={onDecided} />
        )}
        {briefing.status === "discarded" && (
          <Notice urgent>This briefing was discarded. It is kept only as a record.</Notice>
        )}
        {briefing.degraded && (
          <Notice>Your calendar could not be read, so meetings may be missing.</Notice>
        )}
      </div>
      <div className="mt-8 grid gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <section aria-labelledby="items-heading">
          <h2 id="items-heading">What matters</h2>
          <BriefingItems briefing={briefing} tz={view.tz} onChanged={onChanged} />
          <Proposals
            briefing={briefing}
            tz={view.tz}
            now={now}
            isToday={isToday}
            onChanged={onChanged}
          />
          <p className="text-slate mt-8 text-base">
            Written at {clock(briefing.created_at, view.tz)}.{" "}
            <Link href={`/runs/?id=${briefing.run_id}`}>See how</Link>
          </p>
        </section>
        <DayStrip briefing={briefing} day={view.day} tz={view.tz} now={now} />
      </div>
    </>
  );
}

export function Day({ day }: { day: string | null }) {
  const query = day ? `?day=${encodeURIComponent(day)}` : "";
  const { data: view, failure, reload } = useLoad(`/api/briefing${query}`, dayView);
  const now = useNow(reload);
  const [problem, setProblem] = useState("");
  const [read, setRead] = useState<{ day: string; run?: string }>();
  const failed = failure && <Failed failure={failure} onRetry={reload} />;
  if (!view) return failed ?? <Loading />;

  const shown = { day: view.day, run: view.briefing?.run_id };
  if (read?.day !== shown.day || (!read.run && shown.run)) setRead(shown);
  const replaced = read?.day === shown.day && !!read.run && read.run !== shown.run;
  const today = dayOf(now, view.tz);
  return (
    <>
      {failed && <div className="mb-6">{failed}</div>}
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <h1>{longDay(view.day)}</h1>
        <nav aria-label="Days" className="flex flex-wrap gap-x-5">
          <Link href={`/?day=${addDays(view.day, -1)}`}>Day before</Link>
          {view.day !== today && <Link href="/">Today</Link>}
          {view.day < today && <Link href={`/?day=${addDays(view.day, 1)}`}>Day after</Link>}
        </nav>
      </div>
      {view.briefing ? (
        <Written
          view={view}
          now={now}
          isToday={view.day === today}
          problem={problem}
          replaced={replaced}
          onSeen={() => setRead(shown)}
          onChanged={reload}
          onDecided={(found) => {
            setProblem(found);
            reload();
          }}
        />
      ) : (
        <NoBriefing view={view} isToday={view.day === today} />
      )}
    </>
  );
}
