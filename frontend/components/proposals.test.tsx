import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { briefing, day, proposal, serve, show } from "@/lib/testing";
import { Day } from "./day";

const TODAY = "GET /api/briefing";
const NOW = "2026-07-14T09:15:00Z";
const url = (answer: string) => `POST /api/proposals/${proposal.id}/${answer}`;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(NOW) });
});

const withCards = (proposals: unknown[], changes: object = {}) => ({
  body: { ...day, briefing: { ...briefing, proposals, ...changes } },
});
const cards = async () =>
  within(await screen.findByRole("region", { name: "Suggested actions" })).getAllByRole("listitem");

test("each card says in plain words what would change, and why", async () => {
  const report = proposal.sources[0];
  const none = { text: null, due_date: null, priority: null };
  const list = [
    proposal,
    { ...proposal, id: proposal.id.replace(/.$/, "5"), kind: "change_task", task: report },
    { ...proposal, id: proposal.id.replace(/.$/, "6"), kind: "finish_task", task: report, ...none },
    { ...proposal, id: proposal.id.replace(/.$/, "7"), kind: "remember", ...none, text: "Go slow" },
  ];
  serve({ [TODAY]: withCards(list) });
  show(<Day day={null} />);
  const shown = await cards();
  expect(shown[0]).toHaveTextContent(
    "Add the task “Share the report”, due Wednesday 15 July, priority high",
  );
  expect(shown[0]).toHaveTextContent("The report needs readers");
  expect(shown[0]).toHaveTextContent("Based on Write report (task)");
  expect(shown[1]).toHaveTextContent(
    "Change “Write report”: rename it to “Share the report”, due Wednesday 15 July, priority high",
  );
  expect(shown[2]).toHaveTextContent("Mark “Write report” as done");
  expect(shown[3]).toHaveTextContent("Remember “Go slow” for every plan");
});

test("a card is approved, then undone", async () => {
  const user = userEvent.setup();
  let now = proposal;
  const calls = serve({
    [TODAY]: () => withCards([now]),
    [url("approve")]: () => {
      now = { ...proposal, status: "applied", decided_at: NOW };
      return { status: 204 };
    },
    [url("undo")]: () => {
      now = { ...now, status: "undone" };
      return { status: 204 };
    },
  });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: /^Approve: Add the task/ }));
  await user.click(await screen.findByRole("button", { name: /^Undo: Add the task/ }));
  expect(await screen.findByText("Undone")).toBeVisible();
  expect((await cards())[0]!.querySelector("button")).toBeNull();
  expect(calls.map((call) => call.request).filter((one) => one !== TODAY)).toEqual([
    url("approve"),
    url("undo"),
  ]);
});

test("a rejected card has nothing left to press", async () => {
  const user = userEvent.setup();
  let now = proposal;
  serve({
    [TODAY]: () => withCards([now]),
    [url("reject")]: () => {
      now = { ...proposal, status: "rejected", decided_at: NOW };
      return { status: 204 };
    },
  });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: /^Reject: Add the task/ }));
  expect(await screen.findByText("Rejected")).toBeVisible();
  expect(screen.queryByRole("button", { name: /^(Approve|Undo)/ })).toBeNull();
});

test("a refusal says why", async () => {
  const user = userEvent.setup();
  const refused = { status: 409, body: { error: "changed_since" } };
  const applied = { ...proposal, status: "applied", decided_at: NOW };
  serve({ [TODAY]: withCards([applied]), [url("undo")]: refused });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: /^Undo/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The task was changed after that");
});

test("a refusal stays on the page when the new briefing suggests nothing", async () => {
  const user = userEvent.setup();
  let proposals: unknown[] = [proposal];
  serve({
    [TODAY]: () => withCards(proposals),
    [url("approve")]: () => {
      proposals = [];
      return { status: 404, body: { error: "not_found" } };
    },
  });
  show(<Day day={null} />);
  await user.click(await screen.findByRole("button", { name: /^Approve/ }));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull());
  expect(screen.getByRole("alert")).toHaveTextContent("may have been deleted");
});

test("a held briefing must be published first", async () => {
  serve({ [TODAY]: withCards([proposal], { status: "needs_review" }) });
  show(<Day day={null} />);
  expect((await cards())[0]).toHaveTextContent("Publish the briefing to decide");
  expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();
});

test("an old card cannot be approved, and undo ends after a day", async () => {
  const old = { ...proposal, id: proposal.id.replace(/.$/, "5"), status: "applied" };
  const list = [proposal, { ...old, decided_at: "2026-07-13T09:14:00Z" }];
  const past = { ...withCards(list).body, day: "2026-07-13" };
  serve({ "GET /api/briefing?day=2026-07-13": { body: past } });
  show(<Day day="2026-07-13" />);
  const [open, applied] = await cards();
  expect(open).toHaveTextContent("Not decided in time");
  expect(applied).toHaveTextContent("Done");
  expect(screen.queryByRole("button", { name: /^(Approve|Reject|Undo)/ })).toBeNull();
});
