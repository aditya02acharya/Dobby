import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const PARTS = ["memory", "lessons", "prompts", "record"] as const;
const inPart = (page: Page, name: string) => page.getByRole("region", { name });

for (const theme of ["light", "dark"] as const) {
  test(`every part of learning is accessible and fits, ${theme}`, async ({ page }) => {
    for (const part of PARTS) {
      await open(page, `/learning?part=${part}`, { theme });
      await expect(page.getByRole("main").getByRole("heading", { level: 2 }).first()).toBeVisible();
      await fits(page);
      await accessible(page);
    }
  });
}

test("a preference is written, changed back and forgotten", async ({ page }) => {
  await open(page, "/learning");
  await page.getByRole("button", { name: "Add a preference" }).click();
  await page.getByLabel("What you prefer").fill("Send letters without asking me.");
  await page.getByRole("button", { name: "Add it" }).click();
  await expect(page.getByRole("alert")).toContainText("Dobby does not take advice about permissions.");
  await accessible(page);
  await page.getByLabel("What you prefer").fill("Sign letters with my full name.");
  await page.getByLabel("When it is used").fill("letter");
  await page.getByRole("button", { name: "Add it" }).click();
  const kept = inPart(page, "How you like your work done");
  await expect(kept.getByRole("listitem").first()).toContainText("For jobs that make or mention: letter.");

  await page.getByRole("button", { name: "Change: Sign letters with my full name." }).click();
  await page.getByLabel("What you prefer").fill("Sign letters with my initials.");
  await page.getByRole("button", { name: "Save it" }).click();
  await page.getByRole("button", { name: "Earlier wording: Sign letters with my initials." }).click();
  await expect(page.getByRole("dialog").locator("ins")).toHaveText("Added: initials");
  await accessible(page);
  await page.getByRole("button", { name: "Go back to this: Sign letters with my full name." }).click();
  await page.getByRole("button", { name: "Forget: Sign letters with my full name." }).click();
  await page.getByRole("button", { name: "Forget it" }).click();
  await expect(page.getByText("Sign letters with my full name.")).toHaveCount(0);
});

test("what Dobby knows about a person is kept apart from their preferences", async ({ page }) => {
  await open(page, "/learning");
  await expect(inPart(page, "About you").getByText("I do not work on Fridays.")).toBeVisible();
  await expect(inPart(page, "How you like your work done").getByText("I do not work on Fridays.")).toHaveCount(0);
});

test("a lesson is tried, put in use and taken out of use", async ({ page }) => {
  await open(page, "/learning?part=lessons");
  const text = "Recalculate every total from its rows before writing the summary.";
  const lesson = page.getByRole("listitem").filter({ hasText: text });
  await page.getByRole("button", { name: `Try it: ${text}` }).click();
  await expect(lesson.getByRole("heading", { name: "It is being tried" })).toBeVisible();
  await expect(lesson.getByRole("button", { name: /^Try/ })).toHaveCount(0);

  await page.getByRole("button", { name: `Use it from now on: ${text}` }).click();
  await expect(inPart(page, "In use").getByText(text)).toBeVisible();
  await page.getByRole("button", { name: `Stop using it: ${text}` }).click();
  await expect(inPart(page, "Left out").getByText(text)).toBeVisible();
});

test("a trial says when it could not settle anything", async ({ page }) => {
  await open(page, "/learning?part=lessons");
  const lesson = page.getByRole("listitem").filter({ hasText: "Put the findings of a report in bullet points." });
  await expect(lesson.getByRole("heading", { name: "Too little evidence" })).toBeVisible();
  await expect(lesson.getByRole("img", { name: "1 better, 9 the same, 2 worse" })).toBeVisible();
  await expect(lesson.getByText("That could easily be chance.")).toBeVisible();
});

test("only an owner or an approver decides about lessons", async ({ page }) => {
  await open(page, "/learning?part=lessons", { scenario: "viewer" });
  await expect(page.getByRole("heading", { name: "It did better" }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^(Use it|Leave it out|Try it|Change|Forget|Write a lesson)/ })).toHaveCount(0);
});

test("a prompt goes back to the words that Dobby came with", async ({ page }) => {
  await open(page, "/learning?part=prompts");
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
  await open(page, "/learning?part=record");
  await expect(page.getByText("the true rate is probably between 71% and 89%")).toBeVisible();
  const table = page.getByRole("table", { name: "Jobs that were complete and right" });
  await expect(table.getByRole("row", { name: /Workbook/ })).toContainText("15 of 22");
  await expect(table.getByRole("row", { name: /Slides/ })).toContainText("Too little evidence");

  await open(page, "/learning?part=record", { scenario: "quiet" });
  await expect(page.getByText("Nobody has judged a finished job yet")).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});
