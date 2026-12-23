import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { serve } from "@/lib/testing";
import { Shell } from "./shell";

vi.mock("next/navigation", () => ({ usePathname: () => "/tasks/" }));

const SECRET = "Private page";

test("a stranger sees the sign-in form, not the page", async () => {
  serve({ "GET /api/session": { status: 401 } });
  render(<Shell>{SECRET}</Shell>);
  expect(await screen.findByLabelText("Access token")).toBeVisible();
  expect(screen.queryByText(SECRET)).toBeNull();
});

test("a wrong token is explained, the right one opens the page", async () => {
  const user = userEvent.setup();
  let status = 401;
  const calls = serve({
    "GET /api/session": { status: 401 },
    "POST /api/session": () => ({ status }),
  });
  render(<Shell>{SECRET}</Shell>);
  await user.type(await screen.findByLabelText("Access token"), "first");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That is not the access token.");
  status = 204;
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByText(SECRET)).toBeVisible();
  expect(calls.at(-1)?.body).toEqual({ token: "first" });
  expect(screen.getByRole("link", { name: "Tasks" })).toHaveAttribute("aria-current", "page");
});

test("signing out hides the page", async () => {
  const user = userEvent.setup();
  serve({ "GET /api/session": { status: 204 }, "DELETE /api/session": { status: 204 } });
  render(<Shell>{SECRET}</Shell>);
  await user.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Access token")).toBeVisible();
  expect(screen.queryByText(SECRET)).toBeNull();
});

test("a server that is down can be tried again", async () => {
  const user = userEvent.setup();
  let status = 503;
  serve({ "GET /api/session": () => ({ status }) });
  render(<Shell>{SECRET}</Shell>);
  expect(await screen.findByRole("alert")).toHaveTextContent("not answering");
  expect(screen.queryByText(SECRET)).toBeNull();
  status = 204;
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(SECRET)).toBeVisible();
});
