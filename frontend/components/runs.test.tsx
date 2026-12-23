import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { run, RUN, serve, show } from "@/lib/testing";
import { RunDetail } from "./run-detail";
import { RunHistory } from "./run-history";

const OLDER = "00000000-0000-4000-8000-000000000009";

test("lists runs with their outcome and cost, and pages back and forth", async () => {
  const user = userEvent.setup();
  const failed = { ...run, id: OLDER, status: "failed", error_code: "run_timeout" };
  serve({
    "GET /api/runs": { body: { runs: [run], next: RUN } },
    [`GET /api/runs?before=${RUN}`]: { body: { runs: [failed], next: null } },
  });
  show(<RunHistory />);
  const row = await screen.findByRole("row", { name: /14 Jul 2026/ });
  expect(row).toHaveTextContent("Published");
  expect(row).toHaveTextContent("$0.04");
  await user.click(screen.getByRole("button", { name: "Older runs" }));
  expect(await screen.findByText("Failed")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Older runs" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Newer runs" }));
  expect(await screen.findByText("Published")).toBeVisible();
});

test("a held run still says so after the owner decided about it", async () => {
  const held = { ...run, verdict: "escalate" };
  serve({ "GET /api/runs": { body: { runs: [held], next: null } } });
  show(<RunHistory />);
  expect(await screen.findByText("Held by the reviewers")).toBeVisible();
});

test("shows a run's models, tokens, cost and steps", async () => {
  const steps = [
    {
      id: 1,
      name: "plan",
      status: "ok",
      started_at: "2026-07-14T08:00:01Z",
      finished_at: "2026-07-14T08:00:09Z",
      detail: { attempt: 1, nested: { hidden: true } },
    },
  ];
  serve({
    [`GET /api/runs/${RUN}`]: {
      body: {
        ...run,
        models: "openai/x",
        prompt_version: "planner_v1",
        input_tokens: 10234,
        output_tokens: 900,
        degraded: false,
        steps,
      },
    },
  });
  show(<RunDetail id={RUN} />);
  expect(await screen.findByText("10,234 in, 900 out")).toBeVisible();
  expect(screen.getByText("openai/x")).toBeVisible();
  expect(screen.getByText("12.5 s")).toBeVisible();
  const step = screen.getByRole("listitem");
  expect(step).toHaveTextContent("Write the planDone in 8.0 s");
  expect(step).toHaveTextContent("attempt: 1");
  expect(step).not.toHaveTextContent("hidden");
});

test("a run that does not exist says so", async () => {
  serve({ "GET /api/runs/nope": { status: 422, body: { error: "bad_input" } } });
  show(<RunDetail id="nope" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("There is nothing here.");
});
