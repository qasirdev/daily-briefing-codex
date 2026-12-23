import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const TOKEN = "demo-access-token-not-a-secret"; // public: it opens invented data only

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("Access token").fill(TOKEN);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "What matters" })).toBeVisible();
}

/** Anything the page's own policy blocked, or that broke, ends up here. */
function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    const signedOut = message.text().includes("401"); // the first look, before signing in
    if (message.type() === "error" && !signedOut) problems.push(message.text());
  });
  return problems;
}

/** No accessibility error that axe can find, and nothing wider than the screen. */
async function accessible(page: Page, name: string) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`);
  expect(found, name).toEqual([]);
  const extra = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(extra, `${name} scrolls sideways`).toBe(0);
}

test("signing in and out", async ({ page }) => {
  const problems = watch(page);
  await page.goto("/");
  await page.getByLabel("Access token").fill("not-the-access-token");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /token/ })).toBeVisible();
  await signIn(page);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Access token")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Access token")).toBeVisible();
  expect(problems).toEqual([]);
});

test("nothing changes until a suggested action is approved, and undo takes it back", async ({
  page,
}) => {
  const added = page.getByText("Send the design review notes", { exact: true });
  await signIn(page);
  await page.getByRole("link", { name: "Tasks" }).click();
  await expect(page.getByText("Book the dentist", { exact: true })).toBeVisible();
  await expect(added).toHaveCount(0);

  await page.getByRole("link", { name: "Briefing" }).click();
  await page.getByRole("button", { name: /^Approve: Add the task/ }).click();
  await expect(page.getByRole("button", { name: /^Undo: Add the task/ })).toBeVisible();
  await page.getByRole("link", { name: "Tasks" }).click();
  await expect(added).toBeVisible();

  await page.getByRole("link", { name: "Briefing" }).click();
  await page.getByRole("button", { name: /^Undo: Add the task/ }).click();
  await expect(page.getByText("Undone")).toBeVisible();
  await page.getByRole("link", { name: "Tasks" }).click();
  await expect(page.getByText("Book the dentist", { exact: true })).toBeVisible();
  await expect(added).toHaveCount(0);
});

test("an approved preference is one that every plan reads", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: /^Approve: Remember/ }).click();
  await expect(page.getByRole("button", { name: /^Undo: Remember/ })).toBeVisible();
  await page.getByRole("link", { name: "Preferences" }).click();
  await expect(page.getByText("Keep mornings free of appointments")).toBeVisible();
  await page.getByLabel("New preference").fill("Lunch at noon");
  await page.getByRole("button", { name: "Add preference" }).click();
  await expect(page.getByText("Lunch at noon")).toBeVisible();
});

test("a held briefing says why, and is published by the owner", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Day before" }).click();
  const held = page.getByRole("region", { name: "Held for your review" });
  await expect(held).toContainText("Bring the staff list");
  // Checked here, because no later test sees it held.
  await page.setViewportSize({ width: 360, height: 740 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await accessible(page, `held, ${colorScheme}`);
  }
  await held.getByRole("button", { name: "Publish" }).click();
  await expect(held).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "What matters" })).toBeVisible();
  await expect(held).toHaveCount(0);
});

test("an item keeps its answer", async ({ page }) => {
  await signIn(page);
  const useful = page.getByRole("button", { name: /^Useful:/ }).first();
  await useful.click();
  await expect(useful).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(useful).toHaveAttribute("aria-pressed", "true");
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`every page is accessible and fits a small screen, ${colorScheme}`, async ({ page }) => {
    const problems = watch(page);
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width: 360, height: 740 });
    const check = (name: string) => accessible(page, name);
    await page.goto("/");
    await expect(page.getByLabel("Access token")).toBeVisible();
    await check("sign in");
    await signIn(page);
    await check("today");
    await page.getByRole("link", { name: "Day before" }).click();
    await expect(page.getByText("Bring the staff list").first()).toBeVisible();
    await check("yesterday");
    for (const name of ["Tasks", "Preferences", "Runs"]) {
      await page.getByRole("link", { name }).click();
      await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
      await expect(page.getByText("Loading")).toHaveCount(0);
      await check(name);
    }
    await page.getByRole("table").getByRole("link").first().click();
    await expect(page.getByRole("heading", { name: "Steps" })).toBeVisible();
    await check("one run");
    expect(problems).toEqual([]);
  });
}
