import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

// What happens while somebody is looking: new versions, lost answers, other tabs, and the keyboard.

const DEPOT = "/jobs/job_depot";
type Record = { [key: string]: unknown };

/** From now on the server gives this job with something changed. */
async function changeJob(page: Page, change: (job: Record) => void): Promise<void> {
  await page.route("**/api/jobs/job_depot", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as Record;
    change(job);
    await route.fulfill({ response, json: job });
  });
}

/** Something a person says, which every open page then hears of. */
const tellJob = (page: Page) =>
  page.evaluate(() =>
    fetch("/api/jobs/job_depot/commands", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ kind: "steer", text: "Go on.", timing: "after_step" }),
    }).then(() => undefined),
  );

test("a new version does not take the text away from whoever is reading it", async ({ page }) => {
  await open(page, DEPOT);
  await expect(page.getByRole("tabpanel").getByRole("heading").first()).toBeVisible();
  const heading = await page.getByRole("tabpanel").getByRole("heading").first().textContent();
  await changeJob(page, (job) => {
    const [paper] = job["deliverables"] as { current_version: number; versions: { number: number }[] }[];
    const last = paper!.versions.at(-1)!;
    paper!.current_version = 99;
    paper!.versions.push({ ...last, number: 99 });
  });
  const held = Promise.withResolvers<void>();
  await page.route("**/versions/99", async (route) => {
    await held.promise;
    const response = await route.fetch({ url: route.request().url().replace("/versions/99", "/versions/6") });
    const content = (await response.json()) as { text: string; version: number };
    await route.fulfill({ response, json: { ...content, version: 99, marks: [], text: "# The new version\n\nIt has come." } });
  });
  await page.evaluate(() => {
    const sheet = document.querySelector('[role="tabpanel"]')!;
    Object.assign(globalThis, { gone: 0 });
    new MutationObserver(() => {
      if (!sheet.isConnected || sheet.textContent.includes("Reading version")) Object.assign(globalThis, { gone: 1 });
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
  });
  await tellJob(page);
  if (!isPhone(page)) await expect(page.getByRole("button", { name: "Version 99" })).toBeVisible();
  else await expect(page.getByText("Go on.").first()).toBeAttached();
  await expect(page.getByRole("tabpanel").getByRole("heading").first()).toHaveText(heading!);
  held.resolve();
  await expect(page.getByRole("heading", { name: "The new version" })).toBeVisible();
  expect(await page.evaluate(() => (globalThis as unknown as { gone: number }).gone)).toBe(0);
});

test("a job that somebody deleted meanwhile says that it is gone", async ({ page, context }) => {
  await open(page, DEPOT);
  await expect(page.getByRole("tabpanel")).toBeVisible();
  const other = await context.newPage();
  await other.goto("/archive");
  await other.evaluate(() => fetch("/api/jobs/job_depot", { method: "DELETE" }).then(() => undefined));
  await expect(page.getByRole("tabpanel")).toBeHidden();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/no longer|not here|nothing/i);
});

test("a job is deleted after asking once more", async ({ page }) => {
  await open(page, `${DEPOT}?panel=limits`);
  if (!isPhone(page)) await page.getByRole("button", { name: "All limits" }).click();
  await page.getByRole("button", { name: "Delete this job" }).click();
  const asking = page.getByRole("dialog");
  await expect(asking).toContainText("cannot be brought back");
  await asking.getByRole("button", { name: "Keep it" }).click();
  await expect(asking).toBeHidden();
  await page.getByRole("button", { name: "Delete this job" }).click();
  await asking.getByRole("button", { name: "Delete this job and its files" }).click();
  await expect(page).toHaveURL(/\/$/);
});

test("stopping says so in its place when it did not work", async ({ page }) => {
  await open(page, DEPOT);
  await page.route("**/api/jobs/job_depot/commands", (route) =>
    route.fulfill({ status: 503, json: { error: { code: "unavailable", message: "Nothing answers now.", detail: {} } } }),
  );
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("button", { name: "Stop this job" }).click();
  await expect(page.getByRole("dialog").getByRole("alert")).toHaveText("Nothing answers now.");
});

test("the search of the models takes every letter, wherever it is typed", async ({ page }) => {
  await open(page, "/setup?part=models");
  const search = page.getByRole("searchbox", { name: "Search models" });
  await search.pressSequentially("harier", { delay: 10 });
  for (let step = 0; step < 3; step += 1) await search.press("ArrowLeft");
  await search.press("r");
  await search.press("x");
  await search.press("Backspace");
  await expect(search).toHaveValue("harrier");
  await expect(page).toHaveURL(/q=harrier/);
  await expect(page.getByRole("rowheader", { name: /Harrier/ }).first()).toBeVisible();
});

test("the N key can be switched off, and stays off", async ({ page }) => {
  test.skip(isPhone(page), "The choice is on the page where there is a keyboard.");
  await open(page, "/archive");
  await page.getByRole("banner").getByRole("button").first().click();
  await page.getByRole("checkbox", { name: "The N key starts a new job" }).uncheck();
  await page.keyboard.press("Escape");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Past jobs");
  await page.keyboard.press("n");
  await page.waitForTimeout(300);
  await expect(page).toHaveURL(/\/archive$/);
});

test("signing out in one tab ends what every other tab shows", async ({ page, context }) => {
  await open(page, "/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const other = await context.newPage();
  await other.goto("/archive");
  await expect(other.getByRole("heading", { level: 1 })).toHaveText("Past jobs");
  if (isPhone(page)) await page.getByRole("button", { name: "Menu" }).click();
  else await page.getByRole("banner").getByRole("button").first().click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/sign-in/);
  await expect(other).toHaveURL(/sign-in/);
});

test("nothing moves for whoever asked for less movement", async ({ page }) => {
  await open(page, `${DEPOT}?panel=evidence`);
  await expect(page.getByRole("tabpanel")).toBeVisible();
  const moving = await page.evaluate(() =>
    [...document.querySelectorAll("*")].flatMap((element) => {
      const { animationName, animationDuration, transitionDuration } = getComputedStyle(element);
      const longest = Math.max(...transitionDuration.split(",").map(Number.parseFloat));
      return (animationName !== "none" && Number.parseFloat(animationDuration) > 0.01) || longest > 0.01 ? [element.className] : [];
    }),
  );
  expect(moving).toEqual([]);
});

test("the next version is written on a sheet of its own, and not under the text before it", async ({ page }) => {
  await open(page, DEPOT);
  const sheets = page.getByRole("tabpanel").locator("> *");
  await expect(sheets).toHaveCount(2);
  await expect(sheets.nth(1)).toHaveText(/^Being written now\. Not saved, not checked\./);
  await expect(sheets.nth(0)).not.toContainText("Being written now");
});
