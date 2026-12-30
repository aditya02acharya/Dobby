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

test("a job is gone through again, knowing at each point only what was known", async ({ page }) => {
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("link", { name: "Replay" }).click();
  await expect(page).toHaveURL(/\/replay/);
  const known = page.getByRole("region", { name: "Known by then" });
  await expect(page.getByRole("region", { name: "This moment" }).getByRole("heading")).toHaveText("The job was asked for");
  await expect(known).toContainText("Nothing had been read yet.");

  await page.getByRole("button", { name: /Saved version 1 of Briefing/ }).click();
  const work = page.getByRole("region", { name: "The work at this point" });
  await expect(work).toContainText("Neither source says when the remaining buses will carry passengers.");
  await expect(work).not.toContainText("Harrow Lane");
  await expect(known).toContainText("Audit of the electric bus programme: summary");
  await page.getByRole("slider").press("End");
  await expect(work).toContainText("Harrow Lane depot");
});

test("an old request is asked again with one press, and thrown away with two", async ({ page }) => {
  await page.goto("/archive");
  const job = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: ANSWER_TITLE }) }).first();
  await job.getByRole("link", { name: "Start another like it" }).click();
  await expect(page.getByLabel("Line 1 of the brief")).toHaveValue(/electric buses/);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\/job_/);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("button", { name: /^Stop (it|this job)/ }).click();
  await expect(page.getByText(/^Stopped/).first()).toBeVisible();
});

test("a job with files is paused, goes on, is finished early and is deleted", async ({ page, refusals }) => {
  refusals.expect(422, /\/files$/);
  await page.goto("/new");
  await line(page, 1).fill(BRIEFING[0]!);
  await page.locator("input[type=file]").setInputFiles([
    { name: "fleet.csv", mimeType: "text/csv", buffer: Buffer.from("number,kind\n4107,electric\n") },
    { name: "disk.img", mimeType: "application/octet-stream", buffer: Buffer.from([0, 255, 1, 254, 0]) },
    { name: "empty.txt", mimeType: "text/plain", buffer: Buffer.alloc(0) },
  ]);
  const files = page.getByRole("list", { name: "Files" }).getByRole("listitem");
  await expect(files.filter({ hasText: "fleet.csv" })).toContainText("read");
  await expect(files.filter({ hasText: "disk.img" })).toContainText("no text that can be read");
  await expect(files.filter({ hasText: "empty.txt" })).toContainText("empty.txt is empty");
  await page.getByRole("button", { name: "Leave out empty.txt" }).click();
  await page.getByRole("button", { name: "Remove disk.img" }).click();
  await expect(files).toHaveCount(1);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("region", { name: "Your files" }).getByRole("link", { name: "fleet.csv" })).toBeVisible();

  // Paused, it does nothing, and does not claim to.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(BRIEFING_TITLE);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(page.getByRole("button", { name: "Go on" })).toBeVisible();
  await expect(page.getByRole("main").getByText("Paused", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Go on" }).click();
  await expect(page.getByRole("button", { name: "Pause", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("dialog", { name: "Stop this job?" }).getByRole("button", { name: "Finish with what it has" }).click();
  await expect(page.getByText(/^(Ended|Finished) /)).toBeVisible({ timeout: 120_000 });
  await expect(page.getByRole("heading", { name: "What is missing" })).toBeVisible();

  await page.getByRole("button", { name: "All limits" }).click();
  await page.getByRole("button", { name: "Delete this job" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /^Delete/ }).click();
  await expect(page).not.toHaveURL(/\/jobs\//);
});
