import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const DEPOT = "/jobs/job_depot";

/** On a phone the margins are panels, opened from the bar at the foot. */
async function show(page: Page, part: RegExp): Promise<void> {
  if (isPhone(page)) await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: part }).click();
}
const brief = (page: Page) => page.getByRole("region", { name: "Brief" });
const evidence = (page: Page) => page.getByRole("region", { name: /^(Evidence|Proof)$/ });

test("a claim opens its evidence, and the evidence opens the source at the passage", async ({ page }) => {
  await open(page, DEPOT);
  await page.locator('sup[data-claim="4"]').getByRole("button").first().click();
  await expect(evidence(page).getByText("1,200 kW available from the existing").first()).toBeVisible();
  await expect(evidence(page).getByText("Judged by Quarry 2, not the writer").first()).toBeVisible();
  await evidence(page).getByRole("button", { name: "Read it in its place" }).first().click();
  const reader = page.getByRole("dialog", { name: "Connection offer FL-2291" });
  await expect(reader.locator("mark")).toBeInViewport();
  await expect(reader).toContainText("This offer replaces our letter");
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(reader).toBeHidden();
  await expect(evidence(page).getByText("1,200 kW available from the existing").first()).toBeVisible();
});

test("the current note stays in view while the text scrolls, and closes to a line when its words are gone", async ({ page }) => {
  test.skip(isPhone(page), "On a phone the evidence is a panel.");
  await open(page, `${DEPOT}?claim=1`);
  const note = evidence(page).getByRole("article").filter({ hasText: "Vehicle delivery schedule" }).first();
  await expect(note.getByText("Supports the claim")).toBeVisible();
  await page.getByRole("tabpanel").hover();
  await page.mouse.wheel(0, 900);
  await expect(note.getByText("Show it in the text")).toBeInViewport();
  await note.getByRole("button").first().click();
  await expect(note.getByText("Supports the claim")).toBeInViewport();
});

test("notes stand level with their words and never on top of each other", async ({ page }) => {
  test.skip(isPhone(page), "On a phone the evidence is a list.");
  for (const claim of [4, 5, 7]) {
    await open(page, `${DEPOT}?claim=${claim}`);
    await expect(evidence(page).getByRole("article").first()).toBeVisible();
    const boxes = await evidence(page).getByRole("article").filter({ visible: true }).evaluateAll((notes) =>
      notes.map((note) => note.getBoundingClientRect()).map(({ top, bottom }) => ({ top, bottom })).toSorted((a, b) => a.top - b.top),
    );
    for (const [index, box] of boxes.slice(1).entries()) expect(box.top).toBeGreaterThanOrEqual(boxes[index]!.bottom);
  }
});

test("once the notes have slid to their places, none is hidden by one that was open before", async ({ page }) => {
  test.skip(isPhone(page), "On a phone the evidence is a list.");
  await open(page, DEPOT, { moving: true });
  const numbers = page.getByRole("tabpanel").locator("sup[data-claim]").getByRole("button");
  await expect(numbers.first()).toBeVisible();
  for (const number of await numbers.all()) {
    await number.click();
    const current = evidence(page).locator("article[data-current]");
    await expect(current).toBeVisible({ timeout: 2_000 });
    // One that is held at the edge of the bench hides what it would half cover, and nothing else.
    const hiddenForNothing = () =>
      current.evaluate((note) => {
        const own = note.getBoundingClientRect();
        const hidden = [...document.querySelectorAll("article[data-covered]")].map((each) => each.getBoundingClientRect());
        return hidden.filter(({ top, bottom }) => top >= own.bottom || bottom <= own.top).length;
      });
    await expect.poll(hiddenForNothing, { timeout: 2_000 }).toBe(0);
  }
});

test("a line of the brief shows where the text answers it", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /Brief/);
  await brief(page).getByRole("button", { name: /State when each grid connection/ }).click();
  await expect(page.getByRole("button", { name: "This answers line 3 of the brief" })).toBeInViewport();
  await expect(brief(page).getByText("Every date has a passage behind it")).toBeVisible();
  await accessible(page);
});

test("a question is answered where it is asked, and an assumption confirmed", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /Brief/);
  await brief(page).getByRole("button", { name: "Yes, 9 hours" }).click();
  await expect(brief(page).getByRole("button", { name: "Yes, 9 hours" })).toBeHidden();
  await expect(brief(page).getByText("2 to confirm")).toBeVisible();
  await brief(page).getByRole("button", { name: "Confirm", exact: true }).first().click();
  await expect(brief(page).getByText("1 to confirm")).toBeVisible();
});

test("a line is corrected, added and withdrawn in place", async ({ page }) => {
  await open(page, `${DEPOT}?clause=cl_7${isPhone(page) ? "&panel=brief" : ""}`);
  await brief(page).getByRole("button", { name: "Change this line" }).click();
  await brief(page).getByRole("textbox").fill("Three pages at most.");
  await page.keyboard.press("Enter");
  await expect(brief(page).getByRole("button", { name: /Three pages at most/ })).toBeVisible();
  await brief(page).getByRole("button", { name: "Add a line" }).click();
  await brief(page).getByRole("textbox").fill("Say what drivers think.");
  await page.keyboard.press("Enter");
  const added = brief(page).getByRole("button", { name: /Say what drivers think/ });
  await expect(added).toBeVisible();
  await added.click();
  await brief(page).getByRole("button", { name: "Withdraw it" }).click();
  await expect(added).toBeHidden();
});

test("a failed check stands beside its cell, and can be accepted only with a reason", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByRole("tab", { name: /Workbook/ }).click();
  await expect(page.getByRole("gridcell", { name: /562,061/ })).toHaveAttribute("aria-selected", "true");
  await show(page, /Evidence/);
  await expect(evidence(page).getByRole("row", { name: "D7 56,206 0" })).toBeVisible();
  await accessible(page);
  await show(page, /Brief/);
  await brief(page).getByRole("button", { name: "Accept as it is" }).click();
  await expect(brief(page).getByRole("button", { name: "Accept this gap" })).toBeDisabled();
  await brief(page).getByRole("textbox", { name: "Why is this acceptable?" }).fill("Option C is not being chosen.");
  await brief(page).getByRole("button", { name: "Accept this gap" }).click();
  await expect(page.getByText(/Not finished: 5 to run/)).toBeVisible();
});

test("an instruction is received, and kept with what became of it", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /Instruct/);
  const dock = page.getByRole("region", { name: "Instruct" });
  await dock.getByRole("textbox").fill("Leave the table on one page.");
  await expect(dock.getByRole("radio", { name: "After this step" })).toBeChecked();
  await dock.getByRole("button", { name: /Send/ }).click();
  await expect(dock.getByRole("listitem").first()).toContainText("Leave the table on one page.");
  await expect(dock.getByText(/Received|Applied/).first()).toBeVisible();
  await expect(dock.getByRole("textbox")).toHaveValue("");
});

test("selected words can be changed, kept or proved", async ({ page }) => {
  test.skip(isPhone(page), "A mouse selects here.");
  await open(page, DEPOT);
  await page.getByText("Calder Valley Buses. Paper").click({ clickCount: 3 });
  const verbs = page.getByRole("toolbar", { name: "About the selected words" });
  await expect(verbs.getByRole("button")).toHaveText(["Change this", "Keep this wording", "Ask for proof"]);
  await verbs.getByRole("button", { name: "Change this" }).click();
  const dock = page.getByRole("region", { name: "Instruct" });
  await expect(dock.getByRole("textbox")).toBeFocused();
  await expect(dock).toContainText("Calder Valley Buses. Paper");
  await page.getByRole("tabpanel").getByText("Calder Valley Buses. Paper").click({ clickCount: 3 });
  await verbs.getByRole("button", { name: "Keep this wording" }).click();
  // It is settled where it stands. Nothing is asked of the job.
  await expect(page.getByRole("tabpanel").locator("[data-person]").filter({ hasText: "Calder Valley Buses. Paper" })).toBeVisible();
  await expect(dock.getByRole("listitem").filter({ hasText: "Calder Valley Buses" })).toHaveCount(0);
});

test("a long address in the head of a job breaks, and does not run into the stamp", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByText(/^Writing section 4. An assistant/).evaluate((element) => (element.textContent = `Opening ${"registers.calder-valley.example/transport/".repeat(3)}electric-buses`));
  const now = page.getByText("Opening registers.calder-valley.example");
  const words = (await now.boundingBox())!;
  const stamp = (await page.getByRole("button", { name: /^Not finished/ }).boundingBox())!;
  if (!isPhone(page)) expect(words.x + words.width).toBeLessThanOrEqual(stamp.x);
  expect(await now.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
});

test("a person edits the text, and what they changed is a new version", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByRole("button", { name: "Edit the text" }).click();
  const text = page.getByRole("textbox", { name: "Text of Board paper" });
  await text.fill((await text.inputValue()).replace("Paper for the board", "Report for the board"));
  await accessible(page);
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByRole("tabpanel").getByText("Report for the board")).toBeVisible();
  await expect(page.getByRole("button", { name: "Changes since version 6" })).toBeVisible();
  await page.getByRole("button", { name: "Changes since version 6" }).click();
  await expect(page.locator("ins").first()).toBeVisible();
});

test("pause and stop are always on the screen", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByRole("tabpanel").hover();
  await page.mouse.wheel(0, 1_200);
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeInViewport();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Go on" })).toBeInViewport();
  await expect(page.getByText("Paused", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Writing section 4/)).toHaveCount(0);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("button", { name: "Stop this job" }).click();
  await expect(page.getByRole("button", { name: "Stopped", exact: true })).toBeVisible();
  await expect(page.getByText("Stopped at 10:40")).toBeVisible();
});

test("a limit is changed where it stands", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /\$5\.84/);
  const strip = page.getByRole("region", { name: "Limits" });
  if (!isPhone(page)) await strip.getByRole("button", { name: "All limits" }).click();
  await expect(strip.getByText("Research and writing")).toBeVisible();
  await expect(strip.getByText(/call came back without a cost/)).toBeVisible();
  await expect(strip.getByText("Judged by").locator("xpath=following-sibling::dd")).toHaveText("Quarry 2");
  await strip.getByRole("button", { name: "Who else may see this job?" }).click();
  await page.getByRole("checkbox", { name: /Tom Braddock/ }).check();
  await page.keyboard.press("Escape");
  await expect(strip.getByRole("button", { name: /Who else may see this job\?.*Tom Braddock/ })).toBeVisible();
  const limit = strip.getByLabel("Spending limit in dollars");
  await limit.fill("15");
  await limit.blur();
  await expect(limit).toHaveValue(/15/);
  await accessible(page);
});

test("a finished job says what is missing, and asks whether it was right", async ({ page }) => {
  await open(page, "/jobs/job_timetable");
  await expect(page.getByRole("region", { name: "How it came out" })).toContainText("Closes when you add route 14");
  await expect(page.getByText("Partial: 2 gaps")).toBeVisible();
  await accessible(page);
  await page.getByRole("button", { name: "No", exact: true }).click();
  await page.getByRole("textbox", { name: "What was wrong" }).fill("Route 9 was forgotten.");
  await page.getByRole("button", { name: "This was wrong" }).click();
  await expect(page.getByText("You said this was wrong.").filter({ visible: true })).toHaveCount(1);
});

test("a small question gets a slip with its evidence", async ({ page }) => {
  await open(page, "/jobs/job_lease");
  await expect(page.getByRole("heading", { level: 1, name: /How much notice/ })).toBeVisible();
  await expect(page.getByText("not less than twelve months’ notice")).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy with its source" })).toBeVisible();
  await accessible(page);
  await fits(page);
});

for (const theme of ["light", "dark"] as const) {
  test(`every state can be read by everyone, ${theme}`, async ({ page }) => {
    test.slow();
    const states = ["depot?claim=3", "depot?view=pages", "letters", "fire_doors", "stocktake", "survey", "slides", "website", "blocked", "cancelled", "tyres", "queued"];
    for (const state of states) {
      await open(page, `/jobs/job_${state}`, { theme });
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.getByRole("status").filter({ hasText: /^Reading/ })).toHaveCount(0);
      await accessible(page);
      await fits(page);
    }
  });
}

test("a claim opens quickly in sixty pages with 150 claims", async ({ page }) => {
  await open(page, "/jobs/job_long");
  await expect(page.locator("sup[data-claim]")).toHaveCount(150);
  await page.goto(`${new URL("/jobs/job_long", page.url()).href}?claim=140`);
  await expect(page.locator('sup[data-claim="140"]').first()).toBeInViewport();
});

test("a panel on a phone leaves Pause, Stop and the passage in view", async ({ page }) => {
  test.skip(!isPhone(page), "Only a phone has panels.");
  await open(page, DEPOT);
  await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: "Brief" }).click();
  await expect(page.getByRole("button", { name: "Pause" })).toBeInViewport({ ratio: 1 });

  await open(page, `${DEPOT}?claim=5&panel=evidence`);
  const passage = page.locator("sup[data-claim='5']").first();
  await expect.poll(async () => (await passage.boundingBox())!.y).toBeLessThan(page.viewportSize()!.height * 0.3);
});
