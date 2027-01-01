import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

const show = (page: Page, job: string, theme: "light" | "dark" = "light") => open(page, `/jobs/${job}`, { scenario: "forms", theme });
const frame = (page: Page) => page.frameLocator("iframe");
const JOBS = ["job_letter", "job_tiles", "job_plants", "job_owl", "job_red_owl", "job_bins", "job_rota"];

for (const theme of ["light", "dark"] as const) {
  test(`each form of an answer is accessible and fits, ${theme}`, async ({ page }) => {
    for (const job of JOBS) {
      await show(page, job, theme);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.getByText(/^Reading/)).toHaveCount(0);
      await fits(page);
      await accessible(page);
    }
  });
}

test("a letter in an answer is copied by itself, without what is said about it", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await show(page, "job_letter");
  const copy = page.getByRole("button", { name: /^Copy/ });
  await expect(copy, "one for the letter, and none for everything").toHaveCount(1);
  await copy.click();
  await expect(page.getByText("Copied")).toBeVisible();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toMatch(/^Subject: No heating in flat 4 since Sunday\n\nDear Mr Okafor,\n\nThe heating/);
  expect(copied).toMatch(/Kind regards\nMara Lindqvist$/);
});

test("where the browser copies nothing, the letter is selected for the keyboard", async ({ page }) => {
  await show(page, "job_letter");
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard", { value: undefined }));
  await page.getByRole("button", { name: "Copy" }).click();
  await expect(page.getByText("Selected. Copy it with your keyboard.")).toBeVisible();
  expect(await page.evaluate(() => getSelection()!.toString())).toMatch(/^Subject: No heating[^]*Mara Lindqvist$/);
});

test("a page as an answer runs in the place of the words, and has no stamp and no Why", async ({ page }) => {
  await show(page, "job_tiles");
  await frame(page).getByLabel("Long, in metres").fill("3");
  await frame(page).getByLabel("Wide, in metres").fill("2");
  await expect(frame(page).getByText("5 boxes")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Why", exact: true })).toHaveCount(0);
  await expect(page.getByText("Complete", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Print" }), "it is used here").toHaveCount(0);
  await expect(page.getByRole("button", { name: "Copy" })).toHaveCount(0);
  const room = (await page.locator("iframe").boundingBox())!.width;
  expect(room).toBeGreaterThan(isPhone(page) ? 340 : 1_000);
});

test("a sheet for paper is printed by itself, and not with the app around it", async ({ page }) => {
  await show(page, "job_plants");
  await expect(frame(page).getByRole("heading", { name: /Water the plants/ })).toBeVisible();
  const printed: string[] = [];
  await page.exposeFunction("toldToPrint", (title: string) => printed.push(title));
  for (const each of page.frames()) {
    await each.evaluate(() => {
      Object.assign(window, { print: () => (window as unknown as { toldToPrint: (title: string) => void }).toldToPrint(document.title) });
    });
  }
  await page.getByRole("button", { name: "Print" }).click();
  await expect.poll(() => printed).toEqual(["Plants"]);
});

test("a picture for a door is shown, and its PDF comes first", async ({ page }) => {
  await show(page, "job_owl");
  await expect(page.getByRole("img", { name: "Owl" })).toBeVisible();
  const saving = page.waitForEvent("download");
  await page.getByRole("link", { name: "PDF to print" }).click();
  expect((await saving).suggestedFilename()).toBe("owl.pdf");
  await page.getByRole("button", { name: "Other formats" }).click();
  await expect(page.getByRole("link", { name: "owl.svg" })).toBeVisible();
});

test("a PDF of the picture as it was before is not offered, and what is only to be done opens no empty Why", async ({ page }) => {
  await show(page, "job_red_owl");
  await expect(page.getByRole("img", { name: "Owl" })).toBeVisible();
  await expect(page.getByText(/Make sure that every file says the same/)).toBeVisible();
  await expect(page.getByRole("link", { name: "PDF to print" })).toHaveCount(0);
  await expect(page.getByText("owl.pdf")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Why", exact: true })).toHaveCount(0);
});

test("a file for another program stands line by line, with what it cannot say and the way to take it", async ({ page }) => {
  await show(page, "job_bins");
  await expect(page.getByText("Open it from an e-mail on the phone")).toBeVisible();
  await expect(page.locator('[data-line="1"]')).toContainText("BEGIN:VCALENDAR");
  const saving = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download", exact: true }).click();
  const file = await saving;
  expect(file.suggestedFilename()).toBe("bins.ics");
  expect(readFileSync(await file.path(), "utf8")).toMatch(/^BEGIN:VCALENDAR\n/);
  await expect(page.getByRole("button", { name: "Other formats" }), "there is one").toHaveCount(0);
});

test("in a larger job each file says what comes first, and its line is about the newest version", async ({ page }) => {
  await show(page, "job_rota");
  const line = page.getByText("Import it with “First row is a heading”.");
  await expect(line).toBeVisible();
  await expect(page.getByRole("link", { name: "Download", exact: true })).toBeVisible();
  await page.getByRole("tab", { name: /Notice/ }).click();
  await expect(line).toHaveCount(0);
  await expect(page.getByRole("link", { name: "PDF to print" })).toBeVisible();
  await open(page, "/jobs/job_rota?version=1", { scenario: "forms" });
  await expect(page.getByText("This is version 1.")).toBeVisible();
  await expect(line).toHaveCount(0);
});

test("a file of which nothing can be shown says so, and can be taken along", async ({ page }) => {
  await page.route("**/api/jobs/job_bins", async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    Object.assign(job.deliverables[0], { media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", filename: "bins.docx", formats: ["docx", "pdf"] });
    await route.fulfill({ response, json: job });
  });
  // As the server sends it: what is inside a Word file is no text.
  await page.route("**/deliverables/del_bins/versions/1", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), text: null } });
  });
  await show(page, "job_bins");
  await expect(page.getByText("bins.docx cannot be shown here. Download it to open it.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Other formats" }).click();
  await expect(page.getByRole("link", { name: "PDF" })).toBeVisible();
});

test("a small question with several files shows each of them", async ({ page }) => {
  await page.route("**/api/jobs/job_owl", async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    job.deliverables[1].same_as = null;
    job.deliverables[1].title = "Stencil";
    await route.fulfill({ response, json: job });
  });
  await show(page, "job_owl");
  await expect(page.getByRole("tab")).toHaveText([/Owl/, /Stencil/]);
});
