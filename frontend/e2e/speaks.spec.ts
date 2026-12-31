import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { isPhone } from "./checks.ts";
import { open } from "./scene.ts";

// The page is quiet, so silence has to mean that a thing is as it should be. One test for each kind of
// trouble: its sentence is there without a click. What has no place in the work and leaves nothing to
// decide is one tap away on a phone, and the bar at the thumb counts it.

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

/** Every passage of a source is judged like this. */
const judged = (support: string) => (job: Job) => {
  for (const claim of job["claims"]!) for (const passage of claim["evidence"] as Item[]) passage["support"] = support;
};

const PARTIAL = "/jobs/job_timetable";
const DEPOT = "/jobs/job_depot";
const SHELTERS = "/jobs/job_shelters";

test("a line that is not met", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, /^Route 14 has no December figures. The file you supplied stops at 28 November/);
  if (!isPhone(page)) await said(page, "Dobby still has to");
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
  await given(page, "job_timetable", judged("not_judged"));
  await open(page, PARTIAL);
  await said(page, "Nobody has judged this yet.");
});

test("a statement that its source supports only in part", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, "The source supports only part of this.");
});

test("a statement that says more than its source", async ({ page }) => {
  await given(page, "job_timetable", judged("overstated"));
  await open(page, PARTIAL);
  await said(page, "This says more than its source.");
});

test("a statement that its source contradicts", async ({ page }) => {
  await open(page, PARTIAL);
  await said(page, "The source contradicts this.");
});

test("sources that disagree", async ({ page }) => {
  await given(page, "job_timetable", (job) => {
    job["conflicts"] = [{ id: "cf", summary: "Two dates for the roadworks", effect: "", claim_ids: [], source_ids: [], positions: [], resolved: false, resolution: "", settled_by: "" }];
  });
  await open(page, PARTIAL);
  if (isPhone(page)) await page.getByRole("button", { name: "Why", exact: true }).click();
  await page.getByText(/smaller things?, nothing to do/).click();
  await said(page, "Two dates for the roadworks");
});

test("something Dobby assumed", async ({ page }) => {
  await open(page, SHELTERS);
  if (isPhone(page)) await page.getByRole("button", { name: "Look at 1 thing" }).click();
  await said(page, /A shelter lasts twenty years\./);
});

test("something that left Dobby", async ({ page }) => {
  await open(page, SHELTERS);
  await said(page, "Sent to two people.");
});

test("something that nobody read", async ({ page }) => {
  await open(page, "/jobs/job_board");
  // On a phone it is one step away, and the bar counts it.
  if (isPhone(page)) await page.getByRole("button", { name: /^Look at/ }).click();
  await said(page, /Pages 40 to 55 of Zone study were not read/);
});

test("a job that finds nothing new", async ({ page }) => {
  await given(page, "job_depot", (job) => {
    Object.assign(job, { questions: [], stall: { level: "change_approach", obstacle: "The register does not answer.", steps: 12, since: "2026-12-30T10:21:00Z" } });
  });
  // What somebody has to decide comes first, and here nothing is.
  await page.route("**/api/desk", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...((await response.json()) as Item), attention: [] } });
  });
  await open(page, DEPOT);
  await said(page, "Nothing new for 19 minutes");
  await said(page, /The register does not answer\./);
});

test("a job that was stopped", async ({ page }) => {
  await open(page, "/jobs/job_cancelled");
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
  const words = page.getByText("The source contradicts this.").filter({ visible: true });
  await open(page, PARTIAL);
  await expect(words).toHaveCount(1);
  const claim = await page.evaluate(async () => {
    const job = (await (await fetch("/api/jobs/job_timetable")).json()) as { claims: { number: number; evidence: { support: string }[] }[] };
    return job.claims.find(({ evidence }) => evidence.some(({ support }) => support === "contradicted"))!.number;
  });
  await page.locator(`sup[data-claim="${claim}"]`).getByRole("button").first().click();
  await expect(page.getByRole("region", { name: "Why it is so" })).toBeVisible();
  await expect(words).toHaveCount(1);
});
