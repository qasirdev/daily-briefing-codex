import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { serve, show, task, TASK, type Reply } from "@/lib/testing";
import { Tasks } from "./tasks";

const ONE = `/api/tasks/${TASK}`;

function open(replies: Record<string, Reply> = {}, tasks: unknown[] = [task]) {
  const calls = serve({ "GET /api/tasks": () => ({ body: tasks }), ...replies });
  show(<Tasks />);
  return {
    calls,
    user: userEvent.setup(),
    changes: () => calls.filter((c) => c.body !== undefined),
  };
}

test("adds a task, then clears the form", async () => {
  const { user, changes } = open({ "POST /api/tasks": { status: 201, body: task } }, []);
  expect(await screen.findByText(/No open tasks/)).toBeVisible();
  await user.type(screen.getByLabelText("Task"), "  Call the bank ");
  await user.selectOptions(screen.getByLabelText("Priority"), "High");
  await user.click(screen.getByRole("button", { name: "Add task" }));
  expect(changes()).toEqual([
    {
      request: "POST /api/tasks",
      body: { title: "Call the bank", notes: null, due_date: null, priority: 1 },
    },
  ]);
  expect(screen.getByLabelText("Task")).toHaveValue("");
});

test("a refused task keeps what was typed and names the field", async () => {
  const refusal = { status: 422, body: { error: "bad_input", fields: ["due_date"] } };
  const { user } = open({ "POST /api/tasks": refusal }, []);
  await user.type(await screen.findByLabelText("Task"), "Call the bank");
  await user.click(screen.getByRole("button", { name: "Add task" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Check the due date.");
  expect(screen.getByLabelText("Task")).toHaveValue("Call the bank");
});

test("finishing a task keeps its other fields", async () => {
  const { user, changes } = open({ [`PATCH ${ONE}`]: { body: task } });
  await user.click(await screen.findByRole("checkbox", { name: /Write report/ }));
  expect(changes()[0]).toEqual({
    request: `PATCH ${ONE}`,
    body: {
      title: "Write report",
      notes: null,
      due_date: "2026-07-20",
      priority: 1,
      status: "done",
    },
  });
});

test("editing saves the changes and closes the form", async () => {
  const { user, changes } = open({ [`PATCH ${ONE}`]: { body: task } });
  await user.click(await screen.findByRole("button", { name: "Edit Write report" }));
  const list = within(screen.getByRole("region", { name: "Open" }));
  await user.type(list.getByLabelText("Task"), " today");
  await user.click(list.getByRole("button", { name: "Save changes" }));
  expect(changes()[0]?.body).toMatchObject({ title: "Write report today" });
  expect(await screen.findByRole("button", { name: "Edit Write report" })).toBeVisible();
});

test("an edit survives an outage", async () => {
  let down = false;
  const reply = (body: unknown) => () => (down ? { status: 503 } : { body });
  serve({ "GET /api/tasks": reply([task]), [`PATCH ${ONE}`]: reply(task) });
  show(<Tasks />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Edit Write report" }));
  const notes = within(screen.getByRole("region", { name: "Open" })).getByLabelText("Notes");
  await user.type(notes, "Ask Sam first");
  down = true;
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  await screen.findAllByRole("alert");
  await screen.findByRole("button", { name: "Try again" });
  expect(notes).toBeInTheDocument();
  expect(notes).toHaveValue("Ask Sam first");
});

test("by keyboard, a second Enter does not delete, and focus returns to the row", async () => {
  const { user, calls } = open({ [`PATCH ${ONE}`]: { body: task } });
  (await screen.findByRole("button", { name: "Delete Write report" })).focus();
  await user.keyboard("{Enter}");
  expect(screen.getByRole("button", { name: "Keep" })).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(calls.some((call) => call.request.startsWith("DELETE"))).toBe(false);
  expect(screen.getByRole("button", { name: "Delete Write report" })).toHaveFocus();
  await user.click(screen.getByRole("button", { name: "Edit Write report" }));
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  await vi.waitFor(() =>
    expect(screen.getByRole("button", { name: "Edit Write report" })).toHaveFocus(),
  );
});

test("deleting asks first", async () => {
  const { user, calls } = open({ [`DELETE ${ONE}`]: { status: 204 } });
  await user.click(await screen.findByRole("button", { name: "Delete Write report" }));
  expect(calls.some((call) => call.request.startsWith("DELETE"))).toBe(false);
  await user.click(screen.getByRole("button", { name: "Delete" }));
  expect(calls.some((call) => call.request === `DELETE ${ONE}`)).toBe(true);
});

test("a double click adds one task", async () => {
  const { user, changes } = open({ "POST /api/tasks": { status: 201, body: task } }, []);
  await user.type(await screen.findByLabelText("Task"), "Call the bank");
  await user.dblClick(screen.getByRole("button", { name: "Add task" }));
  expect(changes()).toHaveLength(1);
});
