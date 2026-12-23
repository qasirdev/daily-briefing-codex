"use client";

import type { Briefing } from "@/lib/schema";
import { useChange } from "@/lib/use-change";
import { sourceText } from "@/lib/words";
import { ItemFeedback } from "./item-feedback";
import { Notice } from "./notice";

type Props = { briefing: Briefing; tz: string; onChanged: () => void };

/** Calendar and model text is only ever shown as text: no links, no formatting. */
export function BriefingItems({ briefing, tz, onChanged }: Props) {
  const { change, busy, problem } = useChange(onChanged);
  const { items, concerns } = briefing;
  const doubted = new Set(
    briefing.status === "needs_review" ? concerns.map((concern) => concern.entry) : [],
  );
  const notice = (
    <div className="mt-3 empty:hidden">{problem && <Notice urgent>{problem}</Notice>}</div>
  );
  if (items.length === 0) {
    return (
      <>
        {notice}
        <p className="mt-4">Nothing needs your attention today.</p>
      </>
    );
  }
  return (
    <>
      {notice}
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
              {briefing.status === "published" && (
                <ItemFeedback
                  item={item}
                  busy={busy}
                  onAnswer={(useful) => {
                    const url = `/api/briefing/${briefing.run_id}/items/${item.position}/feedback`;
                    void change("PUT", url, { useful });
                  }}
                />
              )}
            </li>
          );
        })}
      </ol>
    </>
  );
}
