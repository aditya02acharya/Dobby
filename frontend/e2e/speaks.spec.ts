import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { isPhone } from "./checks.ts";
import { open } from "./scene.ts";

// The page is quiet, so silence has to mean that a thing is as it should be. One test for each kind of
// trouble: its sentence is there without a click, on a wide screen and on a phone.

type Item = Record<string, unknown>;
type Job = Record<string, Item[]> & { outcome: Item | null; review_model: string; model: string };

/** The server gives this job with something changed. */
async function given(page: Page, id: string, change: (job: Job) => void): Promise<void> {
  await page.route(`**/api/jobs/${id}`, async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as Job;
    change(job);
    await route.fulfill({ response, json: job });
  });
}

/** Said in the page itself, without opening anything. What is only for a screen reader does not count. */
async function said(page: Page, words: RegExp | string): Promise<void> {
  await expect(page.getByText(words).filter({ visible: true }).first()).toBeVisible();
}

const PARTIAL = "/jobs/job_timetable";
const DEPOT = "/jobs/job_depot";
const SHELTERS = "/jobs/job_shelters";

test("a line that is not met", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, /^Route 14 has no December figures. The file you supplied stops at 28 November/);
  if (!isPhone(page)) await said(page, "Not met");
});

test("something that could not be looked up", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, /^Roadworks on Canal Street are named as a cause, but no source gives their dates/);
});

test("something that could not be checked", async ({ page }) => {
  await open(page, "/jobs/job_blocked");
  await said(page, "No file links buses to routes in 2023.");
});

test("a statement that nobody has judged", async ({ page }) => {
  await open(page, DEPOT);
  await said(page, "Nobody has judged this yet.");
});

test("a statement that its source supports only in part", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, "The source supports only part of this.");
});

test("a statement that says more than its source", async ({ page }) => {
  await open(page, DEPOT);
  await said(page, "This says more than its source.");
});

test("a statement that its source contradicts, also above the work", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, "The source contradicts this.");
  await said(page, /^A source contradicts statement 5/);
});

test("sources that disagree", async ({ page }) => {
  await given(page, "job_depot", (job) => {
    for (const conflict of job["conflicts"]!) conflict["resolved"] = false;
  });
  await open(page, DEPOT);
  await said(page, "Sources disagree");
});

test("something Dobby assumed", async ({ page }) => {
  await open(page, SHELTERS);
  await said(page, /A shelter lasts twenty years\./);
});

test("something that left Dobby", async ({ page }) => {
  await open(page, SHELTERS);
  await said(page, "Sent to two people.");
});

test("something that nobody read", async ({ page }) => {
  await open(page, "/jobs/job_board");
  // On a phone it is one step away, in the stamp, so that the work begins on the first screen.
  if (isPhone(page)) await page.getByRole("button", { name: "Complete", exact: true }).click();
  await said(page, /Pages 40 to 55 of Zone study were not read/);
});

test("a job that finds nothing new", async ({ page }) => {
  await given(page, "job_depot", (job) => {
    Object.assign(job, { questions: [], stall: { level: "change_approach", obstacle: "The register does not answer.", steps: 12, since: "2026-12-30T10:21:00Z" } });
  });
  await open(page, DEPOT);
  await said(page, "Nothing new for 19 minutes");
  await said(page, /The register does not answer\./);
});

test("a job that was stopped", async ({ page }) => {
  await open(page, "/jobs/job_cancelled");
  await said(page, "Stopped by you at 15:41.");
  await said(page, "Stopped");
});

test("work that only its writer judged is said where the proof is, and not before", async ({ page }) => {
  await given(page, "job_shelters", (job) => {
    for (const check of job["checks"]!) if (check["method"] === "review") Object.assign(check, { same_model_review: true, reviewer: job.model });
  });
  await open(page, SHELTERS);
  await expect(page.getByText(/which did the work/)).toHaveCount(0);
  await page.getByRole("button", { name: "Complete", exact: true }).click();
  await said(page, /Heron.*, which did the work, judged 4 of them\./);
});

test("a job in good order says nothing of its checks", async ({ page }) => {
  await open(page, "/jobs/job_slides");
  await expect(page.getByRole("img", { name: /^Slide 1/ })).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/passed|supports|judged/i);
});

test("the work begins on the first screen of a phone, whatever there is to say", async ({ page }) => {
  await open(page, SHELTERS);
  const work = page.getByRole("tabpanel").getByRole("heading", { name: "Which shelters to replace first" });
  await expect(work).toBeInViewport({ ratio: 1 });
  if (!isPhone(page)) return;
  const bar = (await page.getByRole("navigation", { name: "Beside the sheet" }).boundingBox())!;
  const at = (await work.boundingBox())!;
  expect(at.y + at.height).toBeLessThan(bar.y);
});

test("what is wrong with a statement is said once beside a text, also with Why open", async ({ page }) => {
  test.skip(isPhone(page), "On a phone Why covers the text.");
  await page.setViewportSize({ width: 1100, height: 900 });
  const words = page.getByText("Nobody has judged this yet.").filter({ visible: true });
  await open(page, DEPOT);
  await expect(words).toHaveCount(1);
  await page.getByRole("button", { name: "Why", exact: true }).click();
  await expect(page.getByRole("region", { name: "Sources" })).toBeVisible();
  await expect(words).toHaveCount(1);
  const claim = await page.evaluate(async () => {
    const job = (await (await fetch("/api/jobs/job_depot")).json()) as { claims: { number: number; evidence: { support: string }[] }[] };
    return job.claims.find(({ evidence }) => evidence.some(({ support }) => support === "not_judged"))!.number;
  });
  await page.locator(`sup[data-claim="${claim}"]`).getByRole("button").first().click();
  await expect(page.getByRole("region", { name: "Why it is so" })).toBeVisible();
  await expect(words).toHaveCount(1);
});
