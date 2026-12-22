import { expect, test, vi } from "vitest";
import { read, send, signedIn } from "./api";
import { taskList } from "./schema";
import { serve, task } from "./testing";

test("a reply that does not match the schema is refused", async () => {
  serve({ "GET /api/tasks": { body: [{ ...task, priority: "high" }] } });
  await expect(read("/api/tasks", taskList)).rejects.toMatchObject({ failure: "unexpected" });
});

test.each([
  [401, "signed_out"],
  [404, "not_found"],
  [409, "conflict"],
  [503, "unavailable"],
  [500, "unexpected"],
])("status %i means %s", async (status, failure) => {
  serve({ "GET /api/tasks": { status, body: { error: "x" } } });
  await expect(read("/api/tasks", taskList)).rejects.toMatchObject({ failure });
});

test("bad input names its fields", async () => {
  serve({ "POST /api/tasks": { status: 422, body: { error: "bad_input", fields: ["title"] } } });
  await expect(send("POST", "/api/tasks", {})).rejects.toMatchObject({ fields: ["title"] });
});

test("a server that cannot be reached is not the same as being signed out", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("network")));
  await expect(signedIn()).rejects.toMatchObject({ failure: "unavailable" });
});
