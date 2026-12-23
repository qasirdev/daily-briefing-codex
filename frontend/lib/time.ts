/** Dates and clock times. A briefing uses its own time zone; run history uses the browser's. */

const LOCALE = "en-GB";

export function clock(iso: string, tz: string): string {
  return new Intl.DateTimeFormat(LOCALE, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: tz,
  }).format(new Date(iso));
}

export function dayAndClock(iso: string, tz: string): string {
  const day = new Intl.DateTimeFormat(LOCALE, { weekday: "long", timeZone: tz }).format(
    new Date(iso),
  );
  return `${day} at ${clock(iso, tz)}`;
}

/** The calendar day of a moment, as YYYY-MM-DD. */
export function dayOf(moment: Date, tz: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: tz,
  });
  return parts.format(moment);
}

/** A calendar day has no time zone, so it is formatted as UTC. */
export function longDay(day: string): string {
  return new Intl.DateTimeFormat(LOCALE, {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}

export function shortDay(day: string): string {
  return new Intl.DateTimeFormat(LOCALE, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${day}T00:00:00Z`));
}

export function addDays(day: string, count: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + count);
  return date.toISOString().slice(0, 10);
}

/** Minutes after midnight on `day`, held to that day when the moment is on another one. */
export function minuteOfDay(moment: Date, day: string, tz: string): number {
  const there = dayOf(moment, tz);
  if (there !== day) return there < day ? 0 : 24 * 60;
  const [hours = 0, minutes = 0] = clock(moment.toISOString(), tz).split(":").map(Number);
  return hours * 60 + minutes;
}

export function seconds(start: string, end: string): string {
  const total = Math.max(0, (Date.parse(end) - Date.parse(start)) / 1000);
  if (total < 59.95) return `${total.toFixed(1)} s`;
  const whole = Math.round(total);
  return `${Math.floor(whole / 60)} min ${whole % 60} s`;
}

export function dollars(cost: number): string {
  return `$${cost.toFixed(cost > 0 && cost < 0.01 ? 4 : 2)}`;
}

export function browserZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}
