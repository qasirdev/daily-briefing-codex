/** Places the day's meetings and focus blocks on a strip drawn to scale. */
import type { Briefing } from "./schema";
import { minuteOfDay } from "./time";

export type Entry = {
  key: string;
  kind: "meeting" | "focus";
  title: string;
  startsAt: string;
  endsAt: string;
};

export type Placed = Entry & { top: number; height: number; lane: number; lanes: number };

export type Strip = { firstHour: number; lastHour: number; entries: Placed[] };

const [USUAL_START, USUAL_END] = [8, 18];

/** Meetings come from what the briefing cites; the strip shows only those. */
export function entriesOf(briefing: Briefing): Entry[] {
  const meetings = new Map<string, Entry>();
  for (const source of briefing.items.flatMap((item) => item.sources)) {
    if (source.kind !== "event" || !source.starts_at || !source.ends_at) continue;
    meetings.set(source.id, {
      key: `event-${source.id}`,
      kind: "meeting",
      title: source.title,
      startsAt: source.starts_at,
      endsAt: source.ends_at,
    });
  }
  const focus = briefing.blocks.map((block, index) => ({
    key: `focus-${index}`,
    kind: "focus" as const,
    title: block.task.title || block.text,
    startsAt: block.starts_at,
    endsAt: block.ends_at,
  }));
  return [...meetings.values(), ...focus].sort(
    (a, b) => Date.parse(a.startsAt) - Date.parse(b.startsAt),
  );
}

/** `top` and `height` are shares of the strip, from 0 to 1. Entries that overlap share its width. */
export function place(entries: Entry[], day: string, tz: string): Strip {
  const spans = entries.map((entry) => ({
    entry,
    start: minuteOfDay(new Date(entry.startsAt), day, tz),
    end: minuteOfDay(new Date(entry.endsAt), day, tz),
  }));
  const firstHour = Math.min(USUAL_START, ...spans.map((s) => Math.floor(s.start / 60)));
  const lastHour = Math.max(USUAL_END, ...spans.map((s) => Math.ceil(s.end / 60)));
  const length = (lastHour - firstHour) * 60;

  const placed: Placed[] = [];
  let group: Placed[] = [];
  let laneEnds: number[] = [];
  const closeGroup = () => {
    for (const entry of group) entry.lanes = laneEnds.length;
    group = [];
    laneEnds = [];
  };
  for (const { entry, start, end } of spans) {
    if (laneEnds.every((laneEnd) => laneEnd <= start)) closeGroup();
    const free = laneEnds.findIndex((laneEnd) => laneEnd <= start);
    const lane = free === -1 ? laneEnds.length : free;
    laneEnds[lane] = end;
    const item: Placed = {
      ...entry,
      top: (start - firstHour * 60) / length,
      height: Math.max(0, end - start) / length,
      lane,
      lanes: 1,
    };
    group.push(item);
    placed.push(item);
  }
  closeGroup();
  return { firstHour, lastHour, entries: placed };
}
