import { expect, test } from "vitest";
import { dayView } from "./schema";
import { entriesOf, place, type Entry } from "./strip";
import { DAY, day, TZ } from "./testing";

const entry = (key: string, start: string, end: string): Entry => ({
  key,
  kind: "meeting",
  title: key,
  startsAt: `${DAY}T${start}:00+01:00`,
  endsAt: `${DAY}T${end}:00+01:00`,
});

test("shows each cited meeting once, with the focus blocks, in time order", () => {
  const briefing = dayView.parse(day).briefing!;
  briefing.items.push({ ...briefing.items[0]!, position: 2 });
  expect(entriesOf(briefing).map((e) => [e.kind, e.title])).toEqual([
    ["meeting", "Standup"],
    ["focus", "Write report"],
  ]);
});

test("places entries to scale in the briefing's time zone", () => {
  const strip = place([entry("a", "09:00", "10:30")], DAY, TZ);
  expect([strip.firstHour, strip.lastHour]).toEqual([8, 18]);
  expect(strip.entries[0]).toMatchObject({ top: 0.1, height: 0.15, lane: 0, lanes: 1 });
});

test("grows to hold early and late entries, and cuts one that runs past midnight", () => {
  const late = { ...entry("late", "21:15", "22:00"), endsAt: "2026-07-15T01:00:00+01:00" };
  const strip = place([entry("early", "06:30", "07:00"), late], DAY, TZ);
  expect([strip.firstHour, strip.lastHour]).toEqual([6, 24]);
  expect(strip.entries[1]!.top + strip.entries[1]!.height).toBeCloseTo(1);
});

test("puts overlapping entries side by side, and only those", () => {
  const strip = place(
    [entry("a", "09:00", "11:00"), entry("b", "10:00", "10:30"), entry("c", "11:00", "12:00")],
    DAY,
    TZ,
  );
  expect(strip.entries.map((e) => [e.key, e.lane, e.lanes])).toEqual([
    ["a", 0, 2],
    ["b", 1, 2],
    ["c", 0, 1],
  ]);
});
