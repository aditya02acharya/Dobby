import type { Page } from "@playwright/test";
import { ANSWER_TITLE, BRIEFING_TITLE, openPastJob, PASSCODE, signIn } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

// From here on a passcode is set, so this comes last. Each test signs in for itself.

const READER = "Vera Novak";
const APPROVER = "Pavel Horak";

async function addPerson(page: Page, name: string, role: RegExp): Promise<void> {
  await page.getByRole("button", { name: "Add a person" }).click();
  const form = page.getByRole("dialog", { name: "Add a person" });
  await form.getByRole("textbox", { name: "Name" }).fill(name);
  await form.getByRole("radio", { name: role }).check();
  await form.getByLabel("Passcode").fill(PASSCODE);
  await form.getByRole("button", { name: "Add this person" }).click();
  await expect(form).toBeHidden();
}

test("the owner takes a passcode, and is not thrown out by doing so", async ({ page, refusals }) => {
  refusals.expect(409, /\/people$/);
  await page.goto("/setup?part=people");
  await expect(page.getByText(/^Nobody has a passcode/)).toBeVisible();

  // Nobody else may have one before an owner has: the server says so, and the form keeps the words.
  await page.getByRole("button", { name: "Add a person" }).click();
  const form = page.getByRole("dialog", { name: "Add a person" });
  await form.getByRole("textbox", { name: "Name" }).fill(READER);
  await form.getByLabel("Passcode").fill(PASSCODE);
  await form.getByRole("button", { name: "Add this person" }).click();
  await expect(form.getByRole("alert")).toContainText("Give an owner a passcode first");
  await form.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "Change Owner" }).click();
  await page.getByLabel("Passcode").fill(PASSCODE);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("row", { name: /^Owner \(you\)/ })).toContainText("Set");
  await addPerson(page, READER, /^Viewer/);
  await addPerson(page, APPROVER, /^Approver/);
  await expect(page.getByRole("row", { name: new RegExp(READER) })).toContainText("Viewer");
  await page.reload();
  await expect(page.getByRole("row", { name: new RegExp(APPROVER) })).toBeVisible();

  // Signing out leads back to the door, and leaves nothing behind.
  refusals.expect(401, /./);
  await page.getByRole("button", { name: "Owner", exact: true }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in/);
  await page.goto("/archive");
  await expect(page).toHaveURL(/\/sign-in\?next=/);
});

test("a wrong passcode is refused, and the right one leads to where the person was going", async ({ page, refusals }) => {
  refusals.expect(401, /./);
  await page.goto("/setup?part=models");
  await expect(page).toHaveURL(/\/sign-in\?next=/);
  await signIn(page, "Owner", "not the passcode");
  await expect(page.getByRole("alert")).toBeVisible();
  await signIn(page, "Owner");
  await expect(page).toHaveURL(/\/setup\?part=models$/);
});

test("a job is shared with somebody who may only read it", async ({ page, browser, refusals }) => {
  refusals.expect(401, /./);
  await page.goto("/");
  await signIn(page, "Owner");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/needs? you/);
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: "All limits" }).click();
  await page.getByRole("button", { name: /^Who else may see this job\?/ }).click();
  await page.getByRole("checkbox", { name: new RegExp(READER) }).check();
  await expect(page.getByRole("button", { name: new RegExp(`^Who else may see this job\\?.*${READER}`) })).toBeVisible();

  const context = await browser.newContext();
  const theirs = await context.newPage();
  await theirs.goto("/archive");
  await signIn(theirs, READER);
  await expect(theirs.getByRole("heading", { level: 1 })).toHaveText("Past jobs");
  await expect(theirs.getByRole("link", { name: BRIEFING_TITLE })).toBeVisible();
  await expect(theirs.getByRole("link", { name: ANSWER_TITLE })).toHaveCount(0);
  await expect(theirs.getByRole("banner").getByRole("link", { name: "New job" })).toHaveCount(0);
  await theirs.getByRole("link", { name: BRIEFING_TITLE }).click();
  await expect(theirs.getByRole("tabpanel", { name: "Briefing" })).toContainText("104 electric buses");
  await theirs.getByRole("button", { name: /^Version \d+$/ }).click();
  await expect(theirs.getByRole("button", { name: "Edit the text" })).toHaveCount(0);
  await context.close();
});

test("a page that stays open notices that its session ended elsewhere", async ({ page, refusals }) => {
  refusals.expect(401, /./);
  await page.goto("/");
  await signIn(page, "Owner");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/needs? you/);
  await page.context().clearCookies();
  // The next thing it asks for is refused, and it leads to the door instead of showing old news.
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Past jobs" }).click();
  await expect(page).toHaveURL(/\/sign-in/);
  await signIn(page, "Owner");
  await expect(page.getByRole("heading", { level: 1, name: "Past jobs" })).toBeVisible();
  await expect(page.getByText("Connection lost.")).toHaveCount(0);
});

test("the one who leaves hands over, and only the owner is left", async ({ page, refusals }) => {
  refusals.expect(401, /./);
  await page.goto("/setup?part=people");
  await signIn(page, "Owner");
  await page.getByRole("button", { name: `Remove ${APPROVER}` }).click();
  await expect(page.getByLabel("Who takes over their unfinished jobs and standing work?").getByRole("option", { name: "Owner (you)" })).toHaveCount(1);
  await page.getByRole("button", { name: "Remove this person" }).click();
  await expect(page.getByRole("row", { name: new RegExp(APPROVER) })).toHaveCount(0);
});
