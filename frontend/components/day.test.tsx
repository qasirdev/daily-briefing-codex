import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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
  expect(await screen.findByRole("region", { name: "Held for your review" })).toBeVisible();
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

test("a newer briefing never takes the old one's place unnoticed", async () => {
  const user = userEvent.setup();
  const other = "0b6f6c1e-3d1f-4f5e-9a55-6d0f3c1b2a99";
  let now: object = HELD;
  const calls = serve({
    [TODAY]: () => ({ body: { ...day, briefing: now } }),
    [`POST /api/briefing/${other}/review`]: { status: 204 },
  });
  show(<Day day={null} />);
  await screen.findByRole("button", { name: "Publish" });
  comeBack();
  expect(screen.queryByRole("alert")).toBeNull();
  now = { ...HELD, run_id: other };
  comeBack();
  expect(await screen.findByRole("alert")).toHaveTextContent("A newer briefing has replaced");
  expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Got it" }));
  await user.click(await screen.findByRole("button", { name: "Publish" }));
  expect(calls.some((call) => call.request === `POST /api/briefing/${other}/review`)).toBe(true);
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

const HELD = {
  ...briefing,
  status: "needs_review",
  concerns: [
    { category: "unsupported_claim", entry: "item:1" },
    { category: "injection_followed", entry: "item:1" },
    { category: "impractical_plan", entry: "block:0" },
    { category: "reviewer_failed", entry: "critic" },
    { category: "a_new_code", entry: "briefing" },
    { category: "private_data", entry: "earlier" },
  ],
};
const DECIDE = `POST /api/briefing/${RUN}/review`;

test("a held briefing lists the concerns and marks what they are about", async () => {
  serve({ [TODAY]: { body: { ...day, briefing: HELD } } });
  show(<Day day={null} />);
  const notice = within(await screen.findByRole("region", { name: "Held for your review" }));
  expect(notice.getAllByRole("listitem").map((line) => line.textContent)).toEqual([
    "“Finish the report first”: it may say something its sources do not.",
    "“Finish the report first”: it may follow a request hidden in a task or meeting.",
    "Focus time for “Write report”: it may not work in practice.",
    "The safety reviewer did not finish, so nobody has checked that part.",
    "The whole plan: a reviewer raised another concern.",
    "An earlier draft of this plan: it may show private details.",
  ]);
  const items = within(screen.getByRole("region", { name: "What matters" }));
  const [first, second] = items.getAllByRole("listitem");
  expect(first).not.toHaveTextContent("Check this");
  expect(second).toHaveTextContent("Check this");
});

test("a concern names the right focus block when they are out of time order", async () => {
  const [block] = briefing.blocks;
  const early = { ...block, position: 1, task: { ...block!.task, title: "Early work" } };
  const blocks = [early, { ...block, position: 0 }]; // in time order, as the server sends them
  serve({ [TODAY]: { body: { ...day, briefing: { ...HELD, blocks } } } });
  show(<Day day={null} />);
  expect(await screen.findByText(/^Focus time for “Write report”/)).toBeVisible();
  expect(screen.queryByText(/^Focus time for “Early work”/)).toBeNull();
});

test.each([
  ["Publish", "publish"],
  ["Discard", "discard"],
])("%s sends the decision and shows the new state", async (name, decision) => {
  const user = userEvent.setup();
  let now: unknown = HELD;
  const calls = serve({
    [TODAY]: () => ({ body: { ...day, briefing: now } }),
    [DECIDE]: () => {
      const status = decision === "publish" ? "published" : "discarded";
      now = { ...HELD, status };
      return { status: 204 };
    },
  });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name }));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name })).toBeNull());
  expect(calls.find((call) => call.request === DECIDE)?.body).toEqual({ decision });
  expect(screen.queryByText(/was discarded/) !== null).toBe(decision === "discard");
});

test("a decision about text that has changed reloads and says so", async () => {
  const user = userEvent.setup();
  serve({ [TODAY]: { body: { ...day, briefing: HELD } }, [DECIDE]: { status: 404 } });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: "Publish" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("changed since you opened it");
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

test("an item is marked useful, and pressing again takes it back", async () => {
  const user = userEvent.setup();
  const url = `PUT /api/briefing/${RUN}/items/0/feedback`;
  let useful: unknown = null;
  const calls = serve({
    [TODAY]: () => {
      const [first, second] = briefing.items;
      return { body: { ...day, briefing: { ...briefing, items: [{ ...first, useful }, second] } } };
    },
    [url]: () => {
      useful = useful ? null : true;
      return { status: 204 };
    },
  });
  show(<Day day={null} />);
  const button = await screen.findByRole("button", { name: "Useful: Standup is at 09:30" });
  expect(button).toHaveAttribute("aria-pressed", "false");
  await user.click(button);
  await vi.waitFor(() => expect(button).toHaveAttribute("aria-pressed", "true"));
  await user.click(button);
  await vi.waitFor(() => expect(button).toHaveAttribute("aria-pressed", "false"));
  const sent = calls.filter((call) => call.request === url).map((call) => call.body);
  expect(sent).toEqual([{ useful: true }, { useful: null }]);
});

test("a refused rating says why, also when the new briefing is empty", async () => {
  const user = userEvent.setup();
  let items: unknown[] = briefing.items;
  serve({
    [TODAY]: () => ({ body: { ...day, briefing: { ...briefing, items } } }),
    [`PUT /api/briefing/${RUN}/items/0/feedback`]: () => {
      items = [];
      return { status: 404 };
    },
  });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: "Useful: Standup is at 09:30" }));
  expect(await screen.findByText("Nothing needs your attention today.")).toBeVisible();
  expect(screen.getByRole("alert")).toBeVisible();
});

test("a held briefing cannot be rated", async () => {
  serve({ [TODAY]: { body: { ...day, briefing: HELD } } });
  show(<Day day={null} />);
  await screen.findByRole("region", { name: "What matters" });
  expect(screen.queryByRole("button", { name: /^Useful/ })).toBeNull();
});
