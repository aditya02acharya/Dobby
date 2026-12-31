import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const PARTS = ["kept", "record", "prompts"] as const;
const inPart = (page: Page, name: string) => page.getByRole("region", { name });
const KEPT = "/setup?part=kept";

for (const theme of ["light", "dark"] as const) {
  test(`what later jobs go by and how well jobs went are accessible and fit, ${theme}`, async ({ page }) => {
    for (const part of PARTS) {
      await open(page, `/setup?part=${part}`, { theme });
      await expect(page.getByRole("main").getByRole("heading", { level: 2 }).first()).toBeVisible();
      await fits(page);
      await accessible(page);
    }
  });
}

test("old addresses lead to where things are now", async ({ page }) => {
  for (const [old, now] of [["", "kept"], ["?part=lessons", "kept"], ["?part=record", "record"], ["?part=prompts&prompt=triage", "prompts&prompt=triage"]]) {
    await open(page, `/learning${old}`);
    await expect(page).toHaveURL(new RegExp(`/setup\\?part=${now}$`));
  }
  await expect(page.getByRole("navigation", { name: "Parts of the setup" }).getByRole("link", { name: "Models" })).toHaveAttribute("aria-current", "page");
});

test("a sentence is written, changed back and forgotten", async ({ page }) => {
  await open(page, KEPT);
  await page.getByRole("button", { name: "Add a sentence" }).click();
  const field = page.getByRole("textbox", { name: "What later jobs should go by" });
  await field.fill("The key is sk-abcdefgh123.");
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(page.getByRole("alert")).toContainText("Leave it out.");
  await field.fill("Sign letters with my full name.");
  await page.getByText("For every kind of work").click();
  await page.getByRole("checkbox", { name: "Document" }).check();
  await accessible(page);
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(inPart(page, "Yours").getByRole("listitem").first()).toContainText("Only for: Document.");

  await page.getByRole("button", { name: "Change: Sign letters with my full name." }).click();
  await field.fill("Sign letters with my initials.");
  await page.getByRole("button", { name: "Save it" }).click();
  await page.getByRole("button", { name: "Change: Sign letters with my initials." }).click();
  await expect(inPart(page, "Earlier wording").getByRole("listitem")).toHaveCount(1);
  await accessible(page);
  await page.getByRole("button", { name: "Go back to this: Sign letters with my full name." }).click();
  await page.getByRole("button", { name: "Forget: Sign letters with my full name." }).click();
  await page.getByRole("button", { name: "Forget it" }).click();
  await expect(page.getByText("Sign letters with my full name.")).toHaveCount(0);
});

test("an owner decides for everybody, with the result of the trial in sight", async ({ page }) => {
  await open(page, KEPT);
  const text = "When two letters from one sender disagree, look for the one that says it replaces the other.";
  const offered = inPart(page, "Offered for everybody");
  await expect(offered.getByRole("heading", { name: "The trial could not show a difference" })).toBeVisible();
  await expect(offered.getByRole("heading", { name: "It is being tried" })).toBeVisible();
  await expect(offered.getByRole("button", { name: /^Use it for everybody/ })).toHaveCount(1);
  await offered.getByRole("button", { name: `Use it for everybody: ${text}` }).click();
  await expect(inPart(page, "Everybody’s").getByText(text)).toBeVisible();
  await page.getByRole("button", { name: `Only for me: ${text}` }).click();
  await expect(inPart(page, "Yours").getByText(text)).toBeVisible();
});

test("one's own is offered, tried and taken back", async ({ page }) => {
  await open(page, KEPT);
  const text = "Board papers put the decision first.";
  const own = page.getByRole("listitem").filter({ hasText: text });
  await page.getByRole("button", { name: `Offer it for everybody: ${text}` }).click();
  await expect(own.getByRole("heading", { name: "It is being tried" })).toBeVisible();
  await page.getByRole("button", { name: `Only for me: ${text}` }).click();
  await expect(own.getByRole("heading", { name: "It is being tried" })).toHaveCount(0);
});

test("who only reads is offered nothing to change", async ({ page }) => {
  await open(page, KEPT, { scenario: "viewer" });
  await expect(page.getByRole("heading", { level: 3 }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Add|Change|Forget|Offer|Use it)/ })).toHaveCount(0);
});

test("what Dobby suggests is kept or not, on the job it comes from", async ({ page }) => {
  await open(page, "/jobs/job_slides");
  const suggestion = inPart(page, "A suggestion for later jobs");
  await expect(suggestion).toContainText("The notes do not say where 61% comes from.");
  await expect(suggestion.getByRole("link", { name: "Stop closure page" })).toBeVisible();
  const [work, asks] = await Promise.all([page.getByText("Slide 4 of 4").boundingBox(), suggestion.boundingBox()]);
  expect(asks!.y).toBeGreaterThan(work!.y); // the work comes first
  await accessible(page);
  await fits(page);
  await suggestion.getByRole("button", { name: "Keep it" }).click();
  await page.getByRole("link", { name: "See what is kept" }).click();
  await expect(inPart(page, "Yours").getByText("Say in the notes for the speaker where each figure comes from.")).toBeVisible();

  await open(page, "/jobs/job_lease");
  await expect(page.getByText("Dobby went by your preferences: “Answer in one or two sentences.”")).toBeVisible();
  await suggestion.getByRole("button", { name: "No" }).click();
  await expect(suggestion).toHaveCount(0);
  await accessible(page);
});

test("a kept line is left out of one job, and a line of a job is kept for others", async ({ page }) => {
  await open(page, `/jobs/job_depot${isPhone(page) ? "?panel=brief" : ""}`);
  const brief = page.getByRole("region", { name: /^What (you|was) asked for$/ });
  await brief.getByRole("button", { name: /Write money as £2\.79m/ }).click();
  await expect(brief.getByText("From your preferences")).toBeVisible();
  await expect(brief.getByRole("button", { name: /Write money as £2\.79m/ })).not.toContainText("If there is room");
  await expect(brief.getByRole("link", { name: "Change it" })).toBeVisible();
  await expect(brief.getByRole("button", { name: "Keep for other jobs" })).toHaveCount(0);
  await brief.getByRole("button", { name: "Not here", exact: true }).click();
  await expect(brief.getByText("Line 8 is taken out.")).toBeVisible();
  await brief.getByRole("button", { name: /^Not here: Change every input/ }).click();
  await expect(brief.getByRole("region", { name: "Ways of working" })).toHaveCount(0);

  await brief.getByRole("button", { name: /Four pages at most/ }).click();
  await brief.getByRole("button", { name: "Keep for other jobs" }).click();
  await expect(page.getByRole("textbox", { name: "What later jobs should go by" })).toHaveValue("Four pages at most, in the board’s format.");
  await accessible(page);
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(page.getByRole("dialog", { name: "Keep a sentence for later jobs" })).toBeHidden();
});

test("a prompt goes back to the words that Dobby came with", async ({ page }) => {
  await open(page, "/setup?part=prompts");
  await page.getByRole("link", { name: /Carry out a substantial job/ }).click();
  await expect(page.getByText("In use: version 1.a41f and version tom-2 with Harrier 9B.")).toBeVisible();
  const optimised = inPart(page, "Version 1.a41f");
  await expect(optimised.getByText("Scored 81 of 100, against 74 for the words before it, on 60 cases.")).toBeVisible();
  await expect(optimised.locator("ins").first()).toContainText("do it once more with other numbers");
  await expect(optimised.getByText(/9 went better, 2 worse and 49 the same/)).toBeVisible();
  await page.getByText("One other wording was tried and not kept").click();
  await expect(page.getByText(/It lost a case about instructions hidden in a source/)).toBeVisible();
  if (isPhone(page)) await accessible(page);

  await optimised.getByRole("button", { name: "Go back to the words Dobby came with" }).click();
  await expect(page.getByText("In use: the words that Dobby came with and version tom-2 with Harrier 9B.")).toBeVisible();
  await inPart(page, "Version tom-2, only with Harrier 9B").getByRole("button", { name: "Stop using it" }).click();
  await expect(page.getByText("In use: the words that Dobby came with. ")).toBeVisible();
  await optimised.getByRole("button", { name: "Use this version" }).click();
  await expect(page.getByText("In use: version 1.a41f. ")).toBeVisible();
});

test("the track record gives a range where there is enough, and says so where there is not", async ({ page }) => {
  await open(page, "/setup?part=record");
  await expect(page.getByText("the true rate is probably between 71% and 89%")).toBeVisible();
  const table = page.getByRole("table", { name: "Jobs that were complete and right" });
  await expect(table.getByRole("row", { name: /Workbook/ })).toContainText("15 of 22");
  await expect(table.getByRole("row", { name: /Slides/ })).toHaveCount(0);

  await open(page, "/setup?part=record", { scenario: "quiet" });
  await expect(page.getByText("Nobody has judged a finished job yet")).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});
