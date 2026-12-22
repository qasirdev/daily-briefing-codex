import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { serve, show, type Reply } from "@/lib/testing";
import { Preferences } from "./preferences";

const ID = "00000000-0000-4000-8000-000000000003";
const LUNCH = { id: ID, text: "Lunch at noon" };

function open(replies: Record<string, Reply> = {}, list: unknown[] = [LUNCH]) {
  const calls = serve({ "GET /api/preferences": () => ({ body: list }), ...replies });
  show(<Preferences />);
  return { calls, user: userEvent.setup() };
}

test("adds a preference, then clears the field", async () => {
  const { calls, user } = open({ "POST /api/preferences": { status: 201, body: LUNCH } }, []);
  expect(await screen.findByText(/No preferences yet/)).toBeVisible();
  await user.type(screen.getByLabelText("New preference"), " Lunch at noon ");
  await user.click(screen.getByRole("button", { name: "Add preference" }));
  expect(calls.find((call) => call.body)?.body).toEqual({ text: "Lunch at noon" });
  expect(screen.getByLabelText("New preference")).toHaveValue("");
});

test("a full list keeps the text and says what to do", async () => {
  const full = { status: 409, body: { error: "preferences_full" } };
  const { user } = open({ "POST /api/preferences": full });
  await user.type(await screen.findByLabelText("New preference"), "One more");
  await user.click(screen.getByRole("button", { name: "Add preference" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Delete one to make room.");
  expect(screen.getByLabelText("New preference")).toHaveValue("One more");
});

test("deleting asks first", async () => {
  const gone = `DELETE /api/preferences/${ID}`;
  const { calls, user } = open({ [gone]: { status: 204 } });
  const row = within(await screen.findByRole("listitem"));
  await user.click(row.getByRole("button", { name: "Delete Lunch at noon" }));
  expect(calls.some((call) => call.request === gone)).toBe(false);
  await user.click(row.getByRole("button", { name: "Delete" }));
  expect(calls.some((call) => call.request === gone)).toBe(true);
});
