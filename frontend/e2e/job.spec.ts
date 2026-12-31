import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

const DEPOT = "/jobs/job_depot";

/** On a phone the margins are panels, opened from the bar at the foot. */
async function show(page: Page, part: RegExp): Promise<void> {
  if (isPhone(page)) await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: part }).click();
}
const brief = (page: Page) => page.getByRole("region", { name: /^What (you|was) asked for$/ });
const why = (page: Page) => page.getByRole("region", { name: "Why", exact: true });
/** Which version it is, and all that can be done with it. On a phone two files leave no room for it beside their names. */
const version = (page: Page, number: number) => page.getByRole("button", { name: isPhone(page) ? "More" : `Version ${number}`, exact: true }).click();

test("a statement says why it is so, and leads to its source at the passage", async ({ page }) => {
  await open(page, DEPOT);
  await page.locator('sup[data-claim="4"]').getByRole("button").first().click();
  await expect(why(page).getByRole("term")).toContainText(["By", "Rests on", "Checked"]);
  await expect(why(page).getByText("1,200 kW available from the existing").first()).toBeVisible();
  await why(page).getByRole("button", { name: "Connection offer FL-2291" }).first().click();
  const reader = page.getByRole("dialog", { name: "Connection offer FL-2291" });
  await expect(reader.locator("mark")).toBeInViewport();
  await expect(reader).toContainText("This offer replaces our letter");
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(reader).toBeHidden();
  await expect(why(page).getByText("1,200 kW available from the existing").first()).toBeVisible();
  await why(page).getByRole("button", { name: "Close" }).filter({ visible: true }).click();
  await expect(why(page).getByRole("term")).toHaveCount(0);
});

test("what is wrong with the selected statement stands with it, and is not listed once more", async ({ page }) => {
  await open(page, `${DEPOT}?claim=3${isPhone(page) ? "&panel=evidence" : ""}`);
  await expect(why(page).getByText("Rests on")).toBeVisible();
  await expect(why(page).getByText("This says more than its source.")).toHaveCount(1);
});

test("a conclusion shows what it falls with, and each leads on to what that rests on", async ({ page }) => {
  await open(page, `${DEPOT}?claim=7${isPhone(page) ? "&panel=evidence" : ""}`);
  const held = why(page).getByRole("listitem");
  await expect(held).toHaveText([/A new transformer at Marsh Road.*Nobody has judged this yet\./, /The first 14 buses arrive.*Vehicle delivery schedule/]);
  await expect(why(page).getByText("Rests on")).toHaveCount(0);
  await accessible(page);
  await fits(page);
  await held.getByRole("button", { name: "The first 14 buses arrive on 6 March 2028" }).press("Enter");
  await expect(why(page).getByText("14 vehicles, week commencing 6 March 2028")).toBeVisible();
  await expect(why(page)).toBeFocused();
});

test("what Dobby assumed stands last and in blue among what a figure falls with", async ({ page }) => {
  await open(page, `/jobs/job_kitchen?claim=8${isPhone(page) ? "&panel=evidence" : ""}`, { scenario: "ended" });
  await expect(why(page).getByText("It could fall with this")).toBeVisible();
  await expect(why(page).getByRole("listitem").last()).toContainText("Dobby assumed this.");
  await accessible(page);
});

test("sources stand by what they do for the work", async ({ page }) => {
  await open(page, `/jobs/job_kitchen?panel=evidence`, { scenario: "ended" });
  const sources = page.getByRole("region", { name: "Sources" });
  await expect(sources.getByRole("heading", { name: "The work rests on" })).toBeVisible();
  await expect(sources.getByRole("listitem").first()).toContainText("2 statements, 1 not fully supported");
  await sources.getByText("Also read: 2").click();
  await expect(sources.getByRole("listitem").last()).toBeVisible();
  await accessible(page);
  await fits(page);
});

test("where there is no room for three columns, the reason comes when something is selected", async ({ page }) => {
  test.skip(isPhone(page), "A phone has panels.");
  await page.setViewportSize({ width: 1100, height: 800 });
  await open(page, DEPOT);
  await expect(page.locator('sup[data-claim="3"]').first()).toBeVisible();
  await expect(why(page)).toHaveCount(0);
  await page.locator('sup[data-claim="7"]').getByRole("button").first().click();
  await expect(why(page).getByText("It could fall with any of these")).toBeVisible();
  await expect(page.locator('sup[data-claim="7"]').first()).toBeInViewport();
  await fits(page);
  await accessible(page);
  await why(page).getByRole("button", { name: "Close" }).click();
  await expect(why(page)).toHaveCount(0);
});

test("a line of the brief shows where the text answers it", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /^Asked for/);
  await brief(page).getByRole("button", { name: /State when each grid connection/ }).click();
  await expect(page.getByText("This answers line 3")).toBeInViewport();
  await accessible(page);
});

test("a question is answered above the work, and a guess in the brief", async ({ page }) => {
  await open(page, DEPOT);
  const guess = page.getByRole("button", { name: /^9 hours, 21:30 to 06:30/ });
  const sent = page.waitForRequest((request) => request.url().endsWith("/answer"));
  await guess.click();
  expect((await sent).postDataJSON()).toMatchObject({ answer: "9 hours, 21:30 to 06:30" }); // the guess in its own words, so that it counts as a yes
  await expect(guess).toBeHidden();
  await show(page, /^Asked for/);
  await expect(brief(page).getByText("Dobby assumed this")).toHaveCount(2);
  await brief(page).getByRole("button", { name: /Costs are in 2026 prices/ }).click();
  await brief(page).getByRole("button", { name: "That is right" }).click();
  await expect(brief(page).getByText("Dobby assumed this")).toHaveCount(1);
});

test("a line is corrected in place, and one taken out can be put back", async ({ page }) => {
  await open(page, `${DEPOT}?clause=cl_7${isPhone(page) ? "&panel=brief" : ""}`);
  await brief(page).getByRole("button", { name: "Correct it" }).click();
  await brief(page).getByRole("textbox").fill("Three pages at most.");
  await page.keyboard.press("Enter");
  const line = brief(page).getByRole("button", { name: /Three pages at most/ });
  await expect(line).toBeVisible();
  await brief(page).getByRole("button", { name: "Take it out" }).click();
  await expect(line).toBeHidden();
  await brief(page).getByRole("button", { name: "Put it back" }).click();
  await expect(line).toBeVisible();
});

test("a failed check stands beside its cell, and can be left as it is", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByRole("tab", { name: /Workbook/ }).click();
  await expect(page.getByRole("gridcell", { name: /562,061/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("gridcell", { name: /562,061/ }).click();
  await why(page).getByRole("button", { name: "Open", exact: true }).click();
  await expect(why(page).getByRole("row", { name: "D7 56,206 0" })).toBeVisible();
  await accessible(page);
  await why(page).getByRole("button", { name: "Leave it" }).click();
  await expect(page.getByRole("tab", { name: "Workbook draft", exact: true })).toBeVisible(); // without its mark
});

test("an instruction is received, and kept with what became of it", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /Tell Dobby/);
  const dock = page.getByRole("region", { name: "Tell Dobby" });
  await dock.getByRole("textbox").fill("Leave the table on one page.");
  await expect(dock.getByRole("radio", { name: "After this step" })).toBeChecked();
  // It is on its way only for a moment, so that is held.
  const { promise: held, resolve: arrive } = Promise.withResolvers<void>();
  await page.route(/\/commands$/, async (route) => {
    await held;
    await route.continue();
  });
  await dock.getByRole("button", { name: /Send/ }).click();
  await expect(dock.getByRole("listitem").first()).toContainText("Leave the table on one page.");
  await expect(dock.getByText("Sending", { exact: true })).toBeVisible();
  arrive();
  await expect(dock.getByRole("textbox")).toHaveValue("");
  await expect(dock.getByText("Sending", { exact: true })).toHaveCount(0);
  // Once Dobby has read it, it is among what was said.
  await dock.getByText(/more things? (was|were) said$/).click();
  await expect(dock.getByRole("listitem").filter({ hasText: "Leave the table on one page." })).toContainText("Dobby read it");
});

test("selected words can be changed, kept or proved", async ({ page }) => {
  test.skip(isPhone(page), "A mouse selects here.");
  await open(page, DEPOT);
  await page.getByText("Calder Valley Buses. Paper").click({ clickCount: 3 });
  const verbs = page.getByRole("toolbar", { name: "About the selected words" });
  await expect(verbs.getByRole("button")).toHaveText(["Change this", "Keep this wording", "Ask for proof"]);
  await verbs.getByRole("button", { name: "Change this" }).click();
  const dock = page.getByRole("region", { name: "Tell Dobby" });
  await expect(dock.getByRole("textbox")).toBeFocused();
  await expect(dock).toContainText("Calder Valley Buses. Paper");
  await page.getByRole("tabpanel").getByText("Calder Valley Buses. Paper").click({ clickCount: 3 });
  await verbs.getByRole("button", { name: "Keep this wording" }).click();
  // It is settled where it stands. Nothing is asked of the job.
  await expect(page.getByRole("tabpanel").locator("[data-person]").filter({ hasText: "Calder Valley Buses. Paper" })).toBeVisible();
  await expect(dock.getByRole("listitem").filter({ hasText: "Calder Valley Buses" })).toHaveCount(0);
});

test("words are selected where they were clicked, whatever would open beside them", async ({ page }) => {
  test.skip(isPhone(page), "A mouse selects here.");
  // Where the column comes only with a selection, it would take half of the text's width.
  await page.setViewportSize({ width: 1100, height: 800 });
  await open(page, DEPOT);
  const words = page.locator('span[data-claim="3"]').first();
  await words.scrollIntoViewIfNeeded();
  const place = () => words.evaluate((element) => element.getClientRects()[0]!.toJSON() as { x: number; y: number });
  const before = await place();
  await page.mouse.click(before.x + 12, before.y + 10, { clickCount: 3, delay: 60 });
  await expect(page.getByRole("toolbar", { name: "About the selected words" })).toBeVisible();
  expect(await page.evaluate(() => getSelection()!.toString())).toContain(await words.innerText());
  await page.waitForTimeout(400); // longer than a single click waits
  expect(await place()).toEqual(before);
  await page.evaluate(() => getSelection()!.removeAllRanges());
  await page.mouse.click(before.x + 12, before.y + 10);
  await expect(why(page).getByText("Rests on")).toBeVisible();
});

test("a tab with a long name and a failed check does not widen the page", async ({ page }) => {
  await open(page, DEPOT);
  await expect(page.getByRole("tab").first()).toBeVisible();
  // What the mark says to a screen reader is placed without room of its own.
  for (const tab of await page.getByRole("tab").all()) {
    await tab.evaluate((element) => element.insertAdjacentHTML("beforeend", ` ${"über zehn Jahre ".repeat(9)}<span class="visually-hidden">failed: </span>`));
  }
  await fits(page);
});

test("a long address in the head of a job breaks, and runs into nothing", async ({ page }) => {
  await open(page, "/jobs/job_coderepair", { scenario: "standing" });
  await page.getByText("Running the test for public holidays alone").evaluate((element) => (element.textContent = `Opening ${"registers.calder-valley.example/transport/".repeat(3)}electric-buses`));
  const now = page.getByText("Opening registers.calder-valley.example");
  const words = (await now.boundingBox())!;
  const [title, pause] = [(await page.getByRole("heading", { level: 1 }).boundingBox())!, (await page.getByRole("button", { name: "Pause" }).boundingBox())!];
  if (isPhone(page)) expect(words.x + words.width).toBeLessThanOrEqual(pause.x);
  else expect(title.x + title.width).toBeLessThanOrEqual(words.x);
  await fits(page);
});

test("a person edits the text, and what they changed is a new version", async ({ page }) => {
  await open(page, DEPOT);
  await version(page, 6);
  await page.getByRole("button", { name: "Edit the text" }).click();
  const text = page.getByRole("textbox", { name: "Text of Board paper" });
  await text.fill((await text.inputValue()).replace("Paper for the board", "Report for the board"));
  await accessible(page);
  await page.getByRole("button", { name: "Save as a new version" }).click();
  await expect(page.getByRole("tabpanel").getByText("Report for the board")).toBeVisible();
  await version(page, 7);
  await page.getByRole("button", { name: "What changed since version 6" }).click();
  await expect(page.locator("ins").first()).toBeVisible();
});

test("pause and stop are always on the screen", async ({ page }) => {
  await open(page, DEPOT);
  await page.getByRole("tabpanel").hover();
  await page.mouse.wheel(0, 1_200);
  await expect(page.getByRole("button", { name: "Stop", exact: true })).toBeInViewport();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Go on" })).toBeInViewport();
  await expect(page.getByText(/^Mara Lindqvist paused it at 10:40/)).toBeVisible();
  await expect(page.getByText(/^Writing section 4/)).toHaveCount(0);
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.getByRole("button", { name: "Stop this job" }).click();
  await expect(page.getByText("Stopped", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /^Details/ }).click();
  await expect(page.getByText(/^Ended at 10:40/)).toBeVisible();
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

test("the assistants are said, without the one that leads them", async ({ page }) => {
  await open(page, DEPOT);
  await show(page, /^(Why|What it found)/);
  const list = page.getByRole("region", { name: "Assistants" });
  await expect(list).toContainText("Workbook repair");
  await expect(list).toContainText("Replacing the typed number in D7");
  await expect(list, "how to do it is told to the assistant").not.toContainText("check every other input cell");
  await expect(list).not.toContainText("Board paper");
});

test("a finished job says what is missing, and asks whether it was right", async ({ page }) => {
  await open(page, "/jobs/job_timetable");
  await expect(page.getByRole("region", { name: "To decide" })).toContainText("Route 14 has no December figures.");
  await expect(page.getByText("Did it do what you asked?"), "something is still open").toHaveCount(0);
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(page.getByRole("region", { name: "Every check" }).getByText("by Mara Lindqvist")).toBeVisible();
  await accessible(page);
  await page.keyboard.press("Escape");
  await accessible(page);
  await open(page, "/jobs/job_repair");
  await page.getByRole("button", { name: "No, change it" }).click();
  // The next thing is to say what should be different, so the cursor is there already.
  await expect(page.getByRole("region", { name: "Go on with this job" }).getByRole("textbox").first()).toBeFocused();
  await expect(page.getByText(/^About/)).toHaveCount(0);
  await expect(page.getByText("You said this was wrong.").filter({ visible: true }).first()).toBeVisible();
});

test("the foot speaks of what a job may do only where it differs, and says who set it", async ({ page }) => {
  await open(page, `${DEPOT}?panel=limits`);
  const strip = page.getByRole("region", { name: "Limits" });
  await expect(strip.getByText("Nothing published after 30 December. Set for this job.")).toBeVisible();
  await expect(strip.getByText(/Asks first|May not|Uses/)).toHaveCount(0);
  await expect(strip.getByText(/held|tokens|prompts/)).toHaveCount(0);
});

test("an old request is asked again from the details of its job", async ({ page }) => {
  await open(page, "/jobs/job_blocked?panel=limits");
  if (!isPhone(page)) await page.getByRole("button", { name: "Details", exact: true }).click();
  await page.getByRole("link", { name: "Start another like it" }).click();
  await expect(page).toHaveURL(/\/new/);
  await expect(page.getByLabel("Line 1 of the brief")).toHaveValue(/fuel/i);
});

test("somebody alone with Dobby sees no word about sharing", async ({ page }) => {
  await open(page, "/new", { scenario: "quiet" });
  await page.getByLabel("Line 1 of the brief").fill("Describe the depot");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\//);
  await page.goto(`${page.url().split("?")[0]}?panel=limits`);
  if (!isPhone(page)) await page.getByRole("button", { name: "All limits" }).click();
  await expect(page.getByRole("button", { name: "Delete this job" })).toBeVisible();
  await expect(page.getByText(/shared with|may see this job|also approve|owners see/i)).toHaveCount(0);
});

test("a small question gets a slip with its reason, and can be gone on with", async ({ page }) => {
  await open(page, "/jobs/job_lease");
  await expect(page.getByRole("heading", { level: 1, name: /How much notice/ })).toBeVisible();
  await expect(page.getByText("not less than twelve months’ notice")).toBeVisible();
  await expect(page.getByText(/^Finished /)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Copy with its source" })).toBeVisible();
  if (isPhone(page)) await page.getByRole("button", { name: "Go on with this job" }).click();
  await expect(page.getByRole("region", { name: "Go on with this job" }).getByRole("textbox").first()).toBeVisible();
  await expect(page.getByText("Complete", { exact: true })).toHaveCount(0);
  await accessible(page);
  await fits(page);
});

test("a small answer says what no program could check", async ({ page }) => {
  const words = "receipt.jpg was read by sight, which no program can check. Compare what matters to you with it.";
  await page.route("**/api/jobs/job_lease", async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    await route.fulfill({ response, json: { ...job, outcome: { ...job.outcome, not_tried: [words] } } });
  });
  await open(page, "/jobs/job_lease");
  await expect(page.getByText(words)).toBeVisible();
});

for (const theme of ["light", "dark"] as const) {
  test(`every state can be read by everyone, ${theme}`, async ({ page }) => {
    test.slow();
    const states = ["depot?claim=3", "depot?view=pages", "letters", "fire_doors", "stocktake", "survey", "slides", "website", "repair", "repair?compare=0", "repair?deliverable=del_package", "lesson", "board", "shelters", "timetable?claim=5", "blocked", "cancelled", "tyres", "queued"];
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
  await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: /^Asked for/ }).click();
  await expect(page.getByRole("button", { name: "Pause" })).toBeInViewport({ ratio: 1 });

  await open(page, `${DEPOT}?claim=5&panel=evidence`);
  const passage = page.locator("sup[data-claim='5']").first();
  await expect.poll(async () => (await passage.boundingBox())!.y).toBeLessThan(page.viewportSize()!.height * 0.3);
});
