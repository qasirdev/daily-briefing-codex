import type { Briefing } from "@/lib/schema";
import { entriesOf, place, type Placed } from "@/lib/strip";
import { clock, dayOf, minuteOfDay } from "@/lib/time";

const REM_PER_HOUR = 4.5;

function box(entry: Placed) {
  return {
    top: `${entry.top * 100}%`,
    height: `${entry.height * 100}%`,
    left: `${(entry.lane / entry.lanes) * 100}%`,
    width: `calc(${100 / entry.lanes}% - 0.25rem)`,
  };
}

/** The day drawn to scale: meetings are solid because they are fixed, focus time is dashed. */
export function DayStrip({
  briefing,
  day,
  tz,
  now,
}: {
  briefing: Briefing;
  day: string;
  tz: string;
  now: Date;
}) {
  const strip = place(entriesOf(briefing), day, tz);
  const hours = Array.from(
    { length: strip.lastHour - strip.firstHour + 1 },
    (_, index) => strip.firstHour + index,
  );
  const elapsed =
    (minuteOfDay(now, day, tz) - strip.firstHour * 60) / ((strip.lastHour - strip.firstHour) * 60);
  const showNow = dayOf(now, tz) === day && elapsed >= 0 && elapsed <= 1;

  return (
    <section aria-labelledby="strip-heading">
      <h2 id="strip-heading">Shape of the day</h2>
      <p className="text-slate mt-1">
        Meetings this briefing mentions are solid. Suggested focus time is dashed.
      </p>
      <div
        className="relative mt-5 ml-14"
        style={{ height: `${(hours.length - 1) * REM_PER_HOUR}rem` }}
      >
        <div aria-hidden="true">
          {hours.map((hour, index) => (
            <div
              key={hour}
              className="border-line absolute inset-x-0 border-t"
              style={{ top: `${(index / (hours.length - 1)) * 100}%` }}
            >
              <span className="text-slate absolute -top-3 -left-14 text-sm tabular-nums">
                {String(hour).padStart(2, "0")}:00
              </span>
            </div>
          ))}
        </div>
        <ol>
          {strip.entries.map((entry) => (
            <li
              key={entry.key}
              style={box(entry)}
              title={entry.title}
              className={`absolute flex min-h-5 flex-wrap content-start gap-x-2 overflow-hidden rounded-sm px-2 text-sm leading-5 ${
                entry.kind === "meeting"
                  ? "bg-harbour text-sheet"
                  : "border-ochre bg-sand text-ink border-2 border-dashed"
              }`}
            >
              <span className="sr-only">{entry.kind === "meeting" ? "Meeting" : "Focus time"}</span>
              <span className="tabular-nums">
                {clock(entry.startsAt, tz)} to {clock(entry.endsAt, tz)}
              </span>
              <span className="min-w-0 font-bold break-words">{entry.title}</span>
            </li>
          ))}
        </ol>
        {showNow && (
          <div
            className="border-brick pointer-events-none absolute -left-3 right-0 border-t-2"
            style={{ top: `${elapsed * 100}%` }}
          >
            <span className="sr-only">It is now {clock(now.toISOString(), tz)}</span>
          </div>
        )}
      </div>
    </section>
  );
}
