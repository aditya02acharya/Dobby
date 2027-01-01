import { ANSWER_TITLE, BRIEFING, BRIEFING_TITLE, line, openPastJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

test("past jobs are found by a word and by how they ended", async ({ page }) => {
  await page.goto("/archive");
  await expect(page.getByRole("link", { name: ANSWER_TITLE })).toBeVisible();
  await page.getByRole("searchbox", { name: "Search past jobs" }).fill("briefing");
  await expect(page.getByRole("link", { name: ANSWER_TITLE })).toHaveCount(0);
  await expect(page.getByRole("link", { name: BRIEFING_TITLE })).toBeVisible();
  await page.getByRole("searchbox", { name: "Search past jobs" }).fill("");
  await page.getByRole("combobox", { name: "Outcome" }).selectOption({ label: "that were stopped" });
  await expect(page.getByRole("link", { name: BRIEFING_TITLE })).toHaveCount(0);
});

test("how a job went is shown by its versions, and leads to the work as it was", async ({ page }) => {
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await page.getByRole("link", { name: "How it went" }).click();
  await expect(page).toHaveURL(/\/replay/);
  await page.getByRole("button", { name: "The whole record, entry by entry" }).click();
  await expect(page.getByRole("list", { name: "Entries of the record" }).getByRole("button", { name: /Dobby paid / }).first()).toBeVisible();
  // An earlier round is told as one step until somebody wants all of it.
  await page.getByRole("region", { name: "Round 1" }).getByRole("button", { name: "Show in full" }).click();
  await page.getByRole("button", { name: /^Version 1/ }).click();
  await page.getByRole("region", { name: "Why it is so" }).getByRole("link", { name: "Open version 1" }).click();
  const sheet = page.getByRole("tabpanel", { name: "Briefing" });
  await expect(sheet).toContainText("Neither source says when the remaining buses will carry passengers.");
  await expect(sheet).not.toContainText("Harrow Lane");
  await page.getByRole("button", { name: /^Show the newest/ }).click();
  await expect(sheet).toContainText("Harrow Lane depot");
});

test("an old request is asked again with one press, and thrown away with two", async ({ page }) => {
  await page.goto("/archive");
  const job = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: ANSWER_TITLE }) }).first();
  await job.getByRole("link", { name: ANSWER_TITLE }).click();
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await page.getByRole("link", { name: "Start another like it" }).click();
  await expect(page.getByLabel("Line 1 of the brief")).toHaveValue(/electric buses/);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\/job_/);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("button", { name: /^Stop (it|this job)/ }).click();
  await expect(page.getByText(/^Stopped/).first()).toBeVisible();
});

test("a job with files is paused, goes on, is finished early and is deleted", async ({ page, refusals }) => {
  refusals.expect(422, /\/files(?:\?|$)/);
  await page.goto("/new");
  await line(page, 1).fill(BRIEFING[0]!);
  await page.getByLabel("Add files").setInputFiles([
    { name: "fleet.csv", mimeType: "text/csv", buffer: Buffer.from("number,kind\n4107,electric\n") },
    { name: "disk.img", mimeType: "application/octet-stream", buffer: Buffer.from([0, 255, 1, 254, 0]) },
    { name: "empty.txt", mimeType: "text/plain", buffer: Buffer.alloc(0) },
  ]);
  const files = page.getByRole("list", { name: "Material" }).getByRole("listitem");
  await expect(files.getByRole("button", { name: "A, fleet.csv", exact: true })).toBeVisible();
  await expect(files.filter({ hasText: "disk.img" })).toContainText("Nothing here opens .img files");
  await expect(files.filter({ hasText: "empty.txt" })).toContainText("empty.txt is empty");
  await page.getByRole("button", { name: "Remove C, empty.txt" }).click();
  await page.getByRole("button", { name: "Remove B, disk.img" }).click();
  await expect(files).toHaveCount(1);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("region", { name: "Material" }).getByRole("button", { name: /fleet\.csv/ })).toBeVisible();

  // Paused, it does nothing, and does not claim to.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(BRIEFING_TITLE);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(page.getByRole("button", { name: "Go on" })).toBeVisible();
  await expect(page.getByRole("main").getByText(/ paused it at /)).toBeVisible();
  await page.getByRole("button", { name: "Go on" }).click();
  await expect(page.getByRole("button", { name: "Pause", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("dialog", { name: "Stop this job?" }).getByRole("button", { name: "Finish with what it has" }).click();
  await expect(page.getByText("Blocked", { exact: true })).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("There is no result.")).toBeVisible();

  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(page.getByText(/^Ended /)).toBeVisible();
  await page.getByRole("button", { name: "Delete this job" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^Delete/ }).click();
  await expect(page).not.toHaveURL(/\/jobs\//);
});
