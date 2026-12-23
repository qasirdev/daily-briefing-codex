import { expect, test } from "vitest";
import { addDays, clock, dayOf, dollars, longDay, minuteOfDay, seconds } from "./time";

test("clock times use the given zone, in summer and winter", () => {
  expect(clock("2026-07-14T08:30:00Z", "Europe/London")).toBe("09:30");
  expect(clock("2026-12-14T08:30:00Z", "Europe/London")).toBe("08:30");
});

test("a calendar day never shifts with the browser's zone", () => {
  expect(longDay("2026-12-22")).toBe("Tuesday 22 December");
  expect(addDays("2026-03-01", -1)).toBe("2026-02-28");
  expect(dayOf(new Date("2026-07-14T23:30:00Z"), "Europe/London")).toBe("2026-07-15");
});

test("minutes are held to the day", () => {
  const at = (iso: string) => minuteOfDay(new Date(iso), "2026-07-14", "Europe/London");
  expect(at("2026-07-14T08:30:00Z")).toBe(570);
  expect(at("2026-07-13T08:30:00Z")).toBe(0);
  expect(at("2026-07-15T08:30:00Z")).toBe(1440);
});

test("durations and costs stay readable when small or long", () => {
  expect(seconds("2026-07-14T08:00:00Z", "2026-07-14T08:00:02.340Z")).toBe("2.3 s");
  expect(seconds("2026-07-14T08:00:00Z", "2026-07-14T08:02:05Z")).toBe("2 min 5 s");
  expect(seconds("2026-07-14T08:00:00Z", "2026-07-14T08:01:59.700Z")).toBe("2 min 0 s");
  expect(seconds("2026-07-14T08:00:00Z", "2026-07-14T08:00:59.970Z")).toBe("1 min 0 s");
  expect([0, 0.0042, 0.1].map(dollars)).toEqual(["$0.00", "$0.0042", "$0.10"]);
});
