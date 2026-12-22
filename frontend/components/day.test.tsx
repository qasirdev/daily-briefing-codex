import { screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { briefing, day, run, RUN, serve, show, type Reply } from "@/lib/testing";
import { Day } from "./day";

const TODAY = "GET /api/briefing";

/** What happens when the person returns to the tab. */
function comeBack() {
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-07-14T09:15:00Z") });
});

test("shows what matters with its sources, and the shape of the day", async () => {
  serve({ [TODAY]: { body: day } });
  show(<Day day={null} />);
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Tuesday 14 July");
  const [first, second] = within(screen.getByRole("region", { name: "What matters" })).getAllByRole(
    "listitem",
  );
  expect(first).toHaveTextContent("Standup is at 09:30Observed from Standup (meeting at 09:30)");
  expect(second).toHaveTextContent("Finish the report firstSuggested from Write report (task)");
  const strip = within(screen.getByRole("region", { name: "Shape of the day" }));
  expect(strip.getAllByRole("listitem").map((entry) => entry.textContent)).toEqual([
    "Meeting09:30 to 10:00Standup",
    "Focus time10:00 to 11:30Write report",
  ]);
  expect(strip.getByText("It is now 10:15")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "See how" })).toHaveAttribute("href", `/runs/?id=${RUN}`);
  expect(screen.queryByRole("link", { name: "Day after" })).toBeNull();
});

test("text from a calendar or a model is never turned into markup", async () => {
  const text = '<img src=x onerror="alert(1)"> [here](https://evil.example)';
  const items = [{ ...briefing.items[0], text }];
  serve({ [TODAY]: { body: { ...day, briefing: { ...briefing, items } } } });
  show(<Day day={null} />);
  expect(await screen.findByText(text)).toBeVisible();
  expect(document.querySelector("img, a[href*='evil']")).toBeNull();
});

test("a held or incomplete briefing says so first", async () => {
  const held = { ...briefing, status: "needs_review", degraded: true };
  serve({ [TODAY]: { body: { ...day, briefing: held } } });
  show(<Day day={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("held for your review");
  expect(screen.getByText(/calendar could not be read/)).toBeVisible();
});

test("a discarded briefing says it is only a record", async () => {
  serve({ [TODAY]: { body: { ...day, briefing: { ...briefing, status: "discarded" } } } });
  show(<Day day={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("This briefing was discarded");
});

test("a run that is still going says since when, and links to it", async () => {
  const going = { ...run, status: "in_progress", finished_at: null };
  serve({ [TODAY]: { body: { ...day, briefing: null, run: going } } });
  show(<Day day={null} />);
  expect(await screen.findByText(/started at 09:00 and has not finished/)).toBeVisible();
  expect(screen.getByRole("link", { name: "See the run" })).toHaveAttribute(
    "href",
    `/runs/?id=${RUN}`,
  );
});

test("an open page moves on to the new day by itself", async () => {
  let body: unknown = day;
  serve({ [TODAY]: () => ({ body }) });
  show(<Day day={null} />);
  await screen.findByRole("heading", { name: "Tuesday 14 July" });
  body = { ...day, day: "2026-07-15", briefing: null, run: null };
  comeBack();
  expect(await screen.findByRole("heading", { name: "Wednesday 15 July" })).toBeVisible();
});

test("a page that cannot refresh keeps what it showed, and says so", async () => {
  let reply: Reply = { body: day };
  serve({ [TODAY]: () => reply });
  show(<Day day={null} />);
  await screen.findByText("Standup is at 09:30");
  reply = { status: 503 };
  comeBack();
  expect(await screen.findByRole("alert")).toHaveTextContent("not answering");
  expect(screen.getByText("Standup is at 09:30")).toBeVisible();
});

test("a failed run says why, and links to it", async () => {
  const failed = { ...run, status: "failed", error_code: "budget_cost" };
  serve({ [TODAY]: { body: { ...day, briefing: null, run: failed } } });
  show(<Day day={null} />);
  expect(await screen.findByRole("alert")).toHaveTextContent("It reached its cost limit.");
});

test("a day without a run says when the next one is", async () => {
  serve({ [TODAY]: { body: { ...day, briefing: null, run: null } } });
  show(<Day day={null} />);
  expect(await screen.findByText(/due on Wednesday at 09:00/)).toBeVisible();
});

test("another day can be opened, and leads back to today", async () => {
  serve({ "GET /api/briefing?day=2026-07-10": { body: { ...day, day: "2026-07-10" } } });
  show(<Day day="2026-07-10" />);
  const link = async (name: string) =>
    (await screen.findByRole("link", { name })).getAttribute("href");
  expect(await link("Day before")).toBe("/?day=2026-07-09");
  expect(await link("Day after")).toBe("/?day=2026-07-11");
  expect(await link("Today")).toBe("/");
  expect(screen.queryByText(/It is now/)).toBeNull();
});

test("an expired session asks to sign in again", async () => {
  serve({ [TODAY]: { status: 401 } });
  const { signedOut } = show(<Day day={null} />);
  await vi.waitFor(() => expect(signedOut).toHaveBeenCalledOnce());
});
