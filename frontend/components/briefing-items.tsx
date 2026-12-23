import type { Briefing, Source } from "@/lib/schema";
import { clock } from "@/lib/time";

function sourceText(source: Source, tz: string): string {
  const name = source.title || "a deleted entry";
  const kind = source.kind === "task" ? "task" : "meeting";
  const when = source.starts_at ? ` at ${clock(source.starts_at, tz)}` : "";
  return `${name} (${kind}${when})`;
}

/** Calendar and model text is only ever shown as text: no links, no formatting. */
export function BriefingItems({ briefing, tz }: { briefing: Briefing; tz: string }) {
  const { items, concerns } = briefing;
  const doubted = new Set(
    briefing.status === "needs_review" ? concerns.map((concern) => concern.entry) : [],
  );
  if (items.length === 0) return <p className="mt-4">Nothing needs your attention today.</p>;
  return (
    <ol className="mt-4 grid gap-5">
      {items.map((item) => {
        const observed = item.label === "observed";
        return (
          <li
            key={item.position}
            className={`border-l-4 pl-4 ${observed ? "border-harbour" : "border-ochre border-dashed"}`}
          >
            <p className="max-w-prose text-lg leading-snug break-words">{item.text}</p>
            {doubted.has(`item:${item.position}`) && (
              <p className="text-brick font-bold">Check this</p>
            )}
            <p className="text-slate mt-1 text-base break-words">
              <strong className={observed ? "text-harbour" : "text-ochre"}>
                {observed ? "Observed" : "Suggested"}
              </strong>{" "}
              from {item.sources.map((source) => sourceText(source, tz)).join(", ")}
            </p>
          </li>
        );
      })}
    </ol>
  );
}
