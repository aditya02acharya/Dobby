import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

const FLAT = "/jobs/job_flat";
const CHOICE = `${FLAT}?choice=cho_flat`;
const sheet = (page: Page) => page.getByRole("region", { name: "Which of the four flats should we take?" });

for (const theme of ["light", "dark"] as const) {
  test(`a choice is one calm sheet, ${theme}`, async ({ page }) => {
    await open(page, FLAT, { theme });
    await page.getByRole("tab", { name: "Comparison" }).click();
    await expect(sheet(page).getByRole("status")).toContainText("Harbour Row 12 comes first.");
    await expect(sheet(page)).toContainText("1,420 € is over your limit of 1,300 €");
    await expect(sheet(page).getByRole("row", { name: /Mill Lane 7/ }).filter({ hasText: "Not known" })).toHaveCount(1);
    await expect(sheet(page)).toContainText("Noise at night of Elm Street 4 is Dobby’s judgement");
    await fits(page);
    await accessible(page);
  });
}

test("every value has its place in the column, and the limit runs between those that keep to it and those that do not", async ({ page }) => {
  await open(page, CHOICE);
  const rent = (flat: string) => sheet(page).getByRole("row", { name: new RegExp(flat) }).filter({ hasText: "€" }).first().getByRole("cell").first();
  const place = async (flat: string) => (await rent(flat).locator("i").boundingBox())!;
  const limit = (await rent("Harbour Row 12").locator(":scope > span").last().boundingBox())!;
  const [least, less, first, most] = [await place("Elm Street 4"), await place("Station Road 31"), await place("Harbour Row 12"), await place("Mill Lane 7")];
  expect([least.x < less.x, less.x < first.x, first.x + first.width < limit.x, limit.x < most.x]).toEqual([true, true, true, true]);
  await expect(sheet(page).getByText("at most 1,300 €")).toHaveCount(1);
  await expect(sheet(page).getByText("less is better")).toHaveCount(2);
});

test("a long word breaks, and moves neither the page nor a column out of sight", async ({ page }) => {
  const word = "Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft";
  await page.route("**/api/jobs/job_flat", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, body: (await response.text()).replaceAll("Elm Street 4", word).replaceAll("noise at night", word) });
  });
  await open(page, CHOICE);
  await expect(sheet(page).getByRole("table").first()).toBeVisible();
  await fits(page);
  expect(await sheet(page).getByRole("table").first().evaluate((table) => table.scrollWidth <= table.parentElement!.clientWidth)).toBe(true);
});

test("the choice can be seen beside a file with a long name", async ({ page }) => {
  await page.route("**/api/jobs/job_flat", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as { deliverables: object[] };
    await route.fulfill({ response, json: { ...job, deliverables: job.deliverables.map((each) => ({ ...each, title: "Which of the four flats" })) } });
  });
  await open(page, FLAT);
  const tab = page.getByRole("tab", { name: "Comparison" });
  await expect(tab).toBeInViewport({ ratio: 0.95 });
  await tab.click();
  await expect(tab).toBeInViewport({ ratio: 0.95 });
  await fits(page);
});

test("what the person said is ink, and what Dobby assumed is blue", async ({ page }) => {
  await open(page, CHOICE);
  await expect(sheet(page).getByRole("combobox", { name: "How much rent counts" })).toHaveAttribute("data-set");
  const assumed = sheet(page).getByRole("combobox", { name: "How much noise at night counts, assumed by Dobby" });
  await expect(assumed).toHaveAttribute("data-guessed");
  await assumed.selectOption("a lot");
  await expect(sheet(page).getByRole("combobox", { name: "How much noise at night counts" })).toHaveAttribute("data-set");
});

test("a changed mind counts at once, and the text can be brought in line", async ({ page }) => {
  await open(page, CHOICE);
  await sheet(page).getByRole("combobox", { name: "How much way to work counts" }).selectOption("not at all");
  await expect(sheet(page).getByRole("status")).toContainText("Elm Street 4 comes first, but it is close.");
  await expect(sheet(page)).toContainText("The text recommends Harbour Row 12, and Elm Street 4 comes first here.");
  await accessible(page);
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/commands"));
  await sheet(page).getByRole("button", { name: "Bring the text in line" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ kind: "revise", text: "Bring the text in line with the choice as it stands now." });
});

test("while Dobby brings the text in line nobody is asked to", async ({ page }) => {
  await open(page, CHOICE);
  await sheet(page).getByRole("combobox", { name: "How much way to work counts" }).selectOption("not at all");
  await sheet(page).getByRole("button", { name: "Bring the text in line" }).click();
  await expect(page.getByText(/Dobby is working on a new version\./)).toBeVisible();
  await expect(sheet(page).getByRole("button", { name: "Bring the text in line" })).toBeHidden();
});

test("a text that still disagrees after another round can be sent back again", async ({ page }) => {
  await open(page, CHOICE);
  await sheet(page).getByRole("combobox", { name: "How much way to work counts" }).selectOption("not at all");
  const inLine = sheet(page).getByRole("button", { name: "Bring the text in line" });
  await expect(inLine).toBeEnabled();
  let round = 1;
  await page.route("**/api/jobs/job_flat", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as object;
    await route.fulfill({ response, json: { ...job, status: "partial", finished_at: "2026-12-30T10:41:00Z", round } });
  });
  await page.route("**/api/jobs/job_flat/commands", async (route) => {
    round = 2; // it ran, and the text still recommends the other flat
    await route.continue();
  });
  await inLine.click();
  await expect(inLine).toBeEnabled();
});

test("what was assumed about it is put right on the sheet, and not with another round", async ({ page }) => {
  await page.route("**/api/jobs/job_flat", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as { outcome: object; choices: object[] };
    const guess = { text: "Noise at night counts some.", why: "If noise at night counted a lot, Elm Street 4 would come first.", clause_id: null, question_id: "qst_noise", changes: "result", ref: "guess_1" };
    const json = { ...job, outcome: { ...job.outcome, guesses: [guess] }, choices: job.choices.map((each) => ({ ...each, question_id: "qst_noise" })) };
    await route.fulfill({ response, json });
  });
  await open(page, FLAT);
  if (isPhone(page)) await page.getByRole("button", { name: /^Look at/ }).click();
  await page.getByRole("button", { name: /^Dobby assumed: Noise at night/ }).click();
  await expect(sheet(page).getByRole("combobox", { name: "How much noise at night counts, assumed by Dobby" })).toBeVisible();
});

test("a value opens where it is from", async ({ page }) => {
  await open(page, CHOICE);
  await sheet(page).getByRole("button", { name: /^980.€\. Where this is from$/ }).click();
  await expect(page.getByText("Elm Street 4 costs 980 € a month.").first()).toBeVisible();
  if (!isPhone(page)) await expect(sheet(page)).toBeVisible();
});

test("the choice is saved as a workbook", async ({ page }) => {
  await open(page, CHOICE);
  const saved = page.waitForEvent("download");
  await sheet(page).getByRole("link", { name: "As a workbook with formulas" }).click();
  expect((await saved).suggestedFilename()).toBe("Which flat.xlsx");
});
