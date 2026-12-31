import { readFile } from "node:fs/promises";
import type { Download, Page } from "@playwright/test";
import { BRIEFING_TITLE, openPastJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

const sheet = (page: Page) => page.getByRole("tabpanel", { name: "Briefing" });

/** Each format by its name in the menu, with how its file begins. */
const FORMATS = [
  { name: "Word document", ending: ".docx", start: "PK" },
  { name: "PDF", ending: ".pdf", start: "%PDF-" },
  { name: "Web page", ending: ".html", start: "<!doctype html>" },
  { name: "Plain text with its marks", ending: ".md", start: "# Electric buses in Velmora" },
];

async function contentOf(download: Download): Promise<string> {
  return (await readFile(await download.path())).toString("latin1");
}

test("a finished file can be saved in each of its formats, under a name of its own", async ({ page, refusals }) => {
  refusals.expect(409, /\/download$/); // a PDF is only made when somebody asks for it
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: "Download", exact: true }).click();
  for (const { name, ending, start } of FORMATS) {
    const [download] = await Promise.all([page.waitForEvent("download", { timeout: 180_000 }), page.getByRole("link", { name, exact: true }).click()]);
    expect(download.suggestedFilename()).toBe(`Briefing${ending}`);
    expect(await contentOf(download)).toMatch(new RegExp(`^${start}`));
  }
});

test("a line rewritten by hand becomes a version of its own, whose PDF is waited for", async ({ page, refusals }) => {
  refusals.expect(409, /\/download$/);
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: /^Version \d+$/ }).click();
  await page.getByRole("button", { name: "Edit the text" }).click();
  const text = page.getByRole("textbox", { name: "Text of Briefing" });
  await text.fill((await text.inputValue()).replace("For the transport committee, as of", "For the members of the transport committee, as of"));
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(sheet(page)).toContainText("For the members of the transport committee");

  // Asked for at once, the PDF is not there yet. The page says so, asks again and saves it.
  await page.getByRole("button", { name: "Download", exact: true }).click();
  const saved = page.waitForEvent("download", { timeout: 180_000 });
  const refused = page.waitForResponse((response) => response.url().includes("/download") && response.status() === 409);
  await page.getByRole("link", { name: "PDF", exact: true }).click();
  await refused;
  await expect(page.getByText("It is being made. It is saved as soon as it is ready.")).toBeVisible();
  expect(await contentOf(await saved)).toMatch(/^%PDF-/);
  await expect(page.getByText("It is being made.")).toBeHidden();
});

test("after a change by hand the checks are made again, all with one press", async ({ page }) => {
  await openPastJob(page, BRIEFING_TITLE);
  await expect(page.getByRole("button", { name: "Partial", exact: true })).toBeVisible();
  await expect(page.getByText(/^Something changed after \d+ checks had been made/)).toBeVisible();
  await page.getByRole("region", { name: "How it came out" }).getByRole("button", { name: "Check it again" }).click();
  await expect(page.getByRole("button", { name: "Complete", exact: true })).toBeVisible({ timeout: 180_000 });
  await expect(sheet(page)).toContainText("For the members of the transport committee");
});

test("wording that is kept is settled at once, and the finished job stays finished", async ({ page }) => {
  await openPastJob(page, BRIEFING_TITLE);
  await expect(page.getByRole("button", { name: "Complete", exact: true })).toBeVisible();
  await sheet(page).getByText(/^The two counts differ/).first().click({ clickCount: 3 });
  const kept = page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/locks"));
  await page.getByRole("button", { name: "Keep this wording" }).click();
  expect((await kept).status()).toBe(201);
  await expect(sheet(page).locator("[data-person]").filter({ hasText: "The two counts differ by 16 buses" }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Complete", exact: true })).toBeVisible();

  // Which passages those are stands with the versions.
  await page.getByRole("button", { name: /^Version \d+$/ }).click();
  await page.getByText("Dobby does not change 2 passages").click();
  const passage = page.getByRole("dialog").getByRole("listitem").filter({ hasText: "The two counts differ" });
  await passage.getByRole("button", { name: "Let Dobby change it" }).click();
  await expect(page.getByText("Dobby does not change 1 passage")).toBeVisible();
});

test("the pages are shown as they will be printed", async ({ page }) => {
  await openPastJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: /^Version \d+$/ }).click();
  await page.getByRole("button", { name: "Show the pages" }).click();
  const first = page.getByRole("img", { name: /page 1/i });
  await expect(first).toBeVisible();
  await expect.poll(() => first.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(400);
});
