import type { Locator, Page } from "@playwright/test";
import { expect } from "@playwright/test";
import type { JobDetail, Session } from "../src/api/contract.ts";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

const SCENES = ["chart", "cups", "garden", "kitchen", "lifts", "tunnel"];
/** Work of kinds that nobody had in mind when the page was made. */
const HELD_OUT = ["orders", "sales", "fractions", "taxes", "rented", "watch", "contract", "money", "invitation", "scans"];

/** The first work in the page, whatever its kind. */
const work = (page: Page): Locator => page.locator("[data-from], [data-kind] img, [role=tabpanel] img").first();
const block = (page: Page): Locator => page.getByRole("region", { name: "To decide" });
const answers = (page: Page): Locator => block(page).getByRole("list").getByRole("button");

async function show(page: Page, scene: string, theme: "light" | "dark" = "light"): Promise<void> {
  const isHeldOut = HELD_OUT.includes(scene);
  await open(page, `/jobs/job_${scene}`, { scenario: isHeldOut ? "held-out" : "ended", theme });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  if (isHeldOut) return;
  await expect(work(page)).toBeVisible();
}

/** The top edge of the work is in the upper part of the screen, however much is open. */
async function beginsHigh(page: Page): Promise<void> {
  expect(await work(page).evaluate((first) => (first.closest("[class*=sheet]") ?? first).getBoundingClientRect().top)).toBeLessThanOrEqual(isPhone(page) ? 580 : 520);
}

/** Changes the job on its way to the page, for a state that no fixture is in. */
async function changed(page: Page, change: (job: JobDetail) => void): Promise<void> {
  await page.route(/\/api\/jobs\/job_\w+$/, async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as JobDetail;
    change(job);
    await route.fulfill({ response, json: job });
  });
}

/** The words of everything that points somewhere or asks for something, in the order of the page. */
async function saidOn(page: Page): Promise<string[]> {
  const why = page.getByRole("button", { name: /^(Why|Look at)( |$)/ });
  if (isPhone(page) && (await why.count()) > 0) await why.click();
  return page.evaluate(() =>
    [...document.querySelectorAll("header p :is(button, bdi), [aria-label='To decide'] :is(h2, p, li), [aria-label='Look at'] li :is(b, span), [aria-label='Also look at'] li :is(b, span), blockquote")]
      .filter((each) => each.querySelector("button, bdi") === null || each.matches("li"))
      .map((each) => each.textContent.trim())
      .filter((words) => words.length > 4),
  );
}

const filled = (page: Page): Promise<number> =>
  page.evaluate(() => {
    const probe = document.body.appendChild(Object.assign(document.createElement("i"), { style: "background: var(--ink)" }));
    const ink = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return [...document.querySelectorAll("button")].filter((each) => each.checkVisibility() && getComputedStyle(each).backgroundColor === ink).length;
  });

for (const scene of SCENES) {
  test(`${scene}: the work stands high, with one question and nothing said twice`, async ({ page }) => {
    await show(page, scene);
    await beginsHigh(page);
    await fits(page);
    await expect(block(page).getByRole("heading", { level: 2 })).toHaveCount(scene === "lifts" ? 0 : 1);
    expect(await filled(page)).toBeLessThanOrEqual(1);
    const said = await saidOn(page);
    expect(said.filter((words, at) => said.some((other, from) => from !== at && other === words))).toEqual([]);
    expect(said.filter((words) => words.includes("…"))).toEqual([]);
    await accessible(page);
  });

  test(`${scene}: is as clear in the dark`, async ({ page }) => {
    await show(page, scene, "dark");
    await accessible(page);
  });
}

for (const scene of HELD_OUT) {
  for (const theme of ["light", "dark"] as const) {
    test(`${scene}: holds for work that nobody had in mind, in the ${theme}`, async ({ page }) => {
      await show(page, scene, theme);
      const asks = !["rented", "watch", "invitation"].includes(scene);
      await expect(block(page).getByRole("heading", { level: 2 })).toHaveCount(asks ? 1 : 0);
      if (asks) expect(await block(page).evaluate((each) => each.getBoundingClientRect().bottom)).toBeLessThanOrEqual(isPhone(page) ? 580 : 520);
      expect(await filled(page)).toBeLessThanOrEqual(1);
      await fits(page);
      await accessible(page);
      const said = await saidOn(page);
      expect(said.filter((words, at) => said.indexOf(words) !== at)).toEqual([]);
    });
  }
}

test("Seven questions come one at a time, five and then two, and the work stays high", async ({ page }) => {
  await changed(page, ({ outcome }) => {
    const { asks } = outcome!.digest;
    outcome!.digest.asks = Array.from({ length: 7 }, (_, at) => ({ ...asks[at % asks.length]!, id: `ask_${at}` }));
  });
  await show(page, "kitchen");
  await beginsHigh(page);
  for (const count of ["1 of 5", "2 of 5", "3 of 5", "4 of 5", "5 of 5", "Two more: 1 of 2"]) {
    await expect(block(page)).toContainText(count);
    await expect(block(page).getByRole("heading")).toHaveCount(1);
    await block(page).getByRole("button", { name: "Next" }).click();
  }
  await expect(block(page)).toContainText("Two more: 2 of 2");
});

test("A job without a digest shows its gaps in the same place, and the work stays high", async ({ page }) => {
  await open(page, "/jobs/job_roof");
  await expect(block(page).getByRole("heading")).toHaveText("What is still open");
  await beginsHigh(page);
  await fits(page);
  expect(await filled(page)).toBeLessThanOrEqual(1);
  await accessible(page);
});

test("The words that the question is about are lit, and Show where brings them into view", async ({ page }) => {
  await show(page, "cups");
  const lit = page.locator("[data-from] [data-lit]");
  await expect(lit.first()).toHaveText(/^Between 8 and 14 percent/);
  await expect(lit.first()).not.toBeInViewport();
  await block(page).getByRole("button", { name: "Show where" }).click();
  await expect(lit.first()).toBeInViewport();
});

test("Pointing at an answer shows in the work what it would say", async ({ page }) => {
  test.skip(isPhone(page), "a finger does not point");
  await show(page, "tunnel");
  const preview = page.locator("[data-from] ins").first();
  await expect(preview).toHaveCount(0);
  await answers(page).first().hover();
  await expect(preview).toBeVisible();
  await page.mouse.move(0, 0);
  await expect(preview).toHaveCount(0);
  await answers(page).first().focus();
  await expect(preview).toBeVisible();
});

test("With the keyboard alone, an answer leads to the next question, and the last to the list and one button", async ({ page }) => {
  await show(page, "kitchen");
  await expect(block(page)).toContainText("1 of 3");
  await answers(page).nth(1).focus();
  await page.keyboard.press("Enter");
  await expect(block(page)).toContainText("You decided: Yes, the school may.");
  const heading = block(page).getByRole("heading");
  await expect(heading).toHaveText("How many of the 420 pupils will eat?");
  await expect(heading).toBeFocused();
  // Past Undo and Next, to the first of the answers.
  await page.keyboard.press("Tab");
  if (await page.getByRole("button", { name: "Next" }).evaluate((each) => each === document.activeElement)) await page.keyboard.press("Tab");
  await expect(answers(page).first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(heading).toHaveText("Can the governors decide without a price for a cold meal?");
  await answers(page).first().press("Enter");
  await expect(heading).toHaveText("What Dobby still has to do");
  await expect(heading).toBeFocused();
  await expect(block(page)).toContainText("Say in the proposal that the school may fit the hood.");
  await beginsHigh(page);
  expect(await filled(page)).toBe(1);
  await accessible(page);

  await block(page).getByRole("button", { name: "Undo the last answer" }).click();
  await expect(heading).toHaveText("Can the governors decide without a price for a cold meal?");
  await answers(page).first().click();
  await block(page).getByRole("button", { name: "Go on" }).click();
  await expect(page.getByText(/Dobby is working on a new version\./)).toBeVisible();
  await expect(block(page)).toHaveCount(0);
});

test("An answer that changes nothing completes the result, and can be undone", async ({ page }) => {
  await show(page, "tunnel");
  await block(page).getByRole("button", { name: "What Dobby still has to do" }).click();
  await block(page).getByRole("button", { name: /^Leave it/ }).click();
  await expect(page.getByText("Dobby can fix:")).toHaveCount(0);
  await answers(page).nth(1).click();
  await expect(block(page)).toContainText("You decided: Only autumn 2031. Nothing in the work changes.");
  await expect(page.getByText("Nothing needs you.")).toBeVisible();
  await expect(page.getByText("Did it do what you asked?").filter({ visible: true })).toBeVisible();
  await block(page).getByRole("button", { name: "Undo" }).click();
  await expect(answers(page)).toHaveCount(3);
});

test("An answer in own words is sent as it was written", async ({ page }) => {
  await show(page, "garden");
  await block(page).getByRole("button", { name: "Another answer" }).click();
  await block(page).getByRole("textbox").fill("Nur mit Namen des Vorstands");
  await block(page).getByRole("button", { name: /^(Send|Answer)/ }).click();
  await expect(block(page)).toContainText("You decided: “Nur mit Namen des Vorstands”.");
});

test("A place in the list is one press away", async ({ page }) => {
  await show(page, "lifts");
  await page.getByRole("banner").or(page.locator("header")).getByRole("button", { name: /By 26 January/ }).first().click();
  await expect(page.locator("[data-from] [data-lit]").first()).toBeInViewport();
});

test("Somebody who may not decide sees the question and whom it waits for", async ({ page }) => {
  await changed(page, (job) => {
    job.may_answer = ["Mara Lindqvist"];
  });
  await page.route(/\/api\/session$/, async (route) => {
    const response = await route.fetch();
    const session = (await response.json()) as Session;
    await route.fulfill({ response, json: { ...session, person: { ...session.person, name: "Jonas Vik", role: "viewer" } } });
  });
  await show(page, "cups");
  await expect(block(page)).toContainText("Waits for Mara Lindqvist.");
  await expect(page.getByText(/needs? you|Waits for you/)).toHaveCount(0);
  await expect(answers(page)).toHaveCount(0);
});

test("Whether something arrived is told of the letter itself, and no other words are offered", async ({ page }) => {
  await show(page, "taxes");
  await expect(answers(page)).toHaveCount(2);
  await expect(block(page).getByRole("button", { name: "Another answer" })).toHaveCount(0);
  await expect(block(page), "it is written down at once").not.toContainText("You can undo your answer.");
  const sent = page.waitForRequest(/\/actions\/act_tax\/resolve$/);
  await answers(page).first().click();
  expect((await sent).postDataJSON()).toMatchObject({ happened: true });
  await expect(answers(page)).toHaveCount(0);
});

test("A column with nothing in it has no heading, and a phone no button for it", async ({ page }) => {
  await show(page, "orders");
  await expect(page.getByRole("button", { name: /^(Why|What it found|\d+ source)/ })).toHaveCount(0);
  if (!isPhone(page)) await expect(page.getByRole("heading", { name: "Why", exact: true }), "the work has its room").toHaveCount(0);
});

test("Every answer begins at the same edge, whichever way it is written", async ({ page }) => {
  await show(page, "contract");
  const edges = await answers(page).evaluateAll((each) =>
    each.map((one) => {
      const words = document.createRange();
      words.selectNodeContents(one.querySelector("bdi")!);
      return words.getBoundingClientRect().left;
    }),
  );
  expect(edges).toHaveLength(3);
  expect(Math.max(...edges) - Math.min(...edges)).toBeLessThan(1);
});

test("A whole file is one press away, and cells far down come into view", async ({ page }) => {
  await show(page, "money");
  await page.locator("header").getByRole("button", { name: "Annex" }).click();
  await expect(page.getByRole("tab", { name: "Annex" })).toHaveAttribute("aria-selected", "true");
  await show(page, "sales");
  await block(page).getByRole("button", { name: "Show where" }).click();
  await expect(page.getByRole("gridcell", { name: "O-1187" })).toBeInViewport();
});

test("What is wrong is told in the list, one press from the line under the title, and each leads to its place", async ({ page }) => {
  await show(page, "kitchen");
  await expect(page.getByRole("region", { name: "Also look at" }), "a name alone says nothing").toHaveCount(0);
  await page.locator("header").getByRole("button", { name: "2 more" }).click();
  await expect(block(page).getByRole("heading")).toHaveText("What Dobby still has to do");
  await block(page).getByRole("button", { name: /^Show where: Say how the 24 hours/ }).click();
  await expect(page.locator("[data-from] [data-wrong]").filter({ hasText: "one cook and two kitchen assistants" }).first()).toBeInViewport();
  await show(page, "money");
  await block(page).getByRole("button", { name: "What Dobby still has to do" }).click();
  await expect(block(page).getByRole("listitem")).toHaveCount(4);
  await expect(block(page).getByRole("button", { name: "Go on", exact: true }), "that and its price are the question itself").toHaveCount(0);
  await block(page).getByRole("button", { name: "1 question still open" }).click();
  await expect(answers(page)).toHaveCount(2);
});

test("Every file can be reached with a mouse, however many there are", async ({ page }) => {
  test.skip(isPhone(page), "a finger moves the line");
  await page.setViewportSize({ width: 1100, height: 800 });
  await show(page, "money");
  await page.getByRole("button", { name: "All 9 files" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Financing" }).click();
  await expect(page.getByRole("tab", { name: "Financing" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tab", { name: "Financing" })).toBeInViewport({ ratio: 0.9 });
  await show(page, "kitchen");
  await expect(page.getByRole("button", { name: /^All / })).toHaveCount(0);
});

test("The same picture in two forms has one tab and two downloads", async ({ page }) => {
  await show(page, "chart");
  await expect(page.getByRole("tab")).toHaveText(["Graph of the gap", "Notes on the graph"]);
  await expect(block(page), "nobody can mark a part of a picture").toContainText("Where: under the lines");
  await page.getByRole("button", { name: isPhone(page) ? "More" : "Download", exact: true }).click();
  await expect(page.getByRole("dialog").getByRole("link")).toHaveText(["gap.png", "gap.svg"]);
});

test("In a set of files, those that the question is about come first", async ({ page }) => {
  await show(page, "scans");
  const files = page.getByRole("navigation", { name: "Files of the project" }).getByRole("button");
  await expect(files.nth(0)).toHaveAttribute("aria-current", "true");
  await expect(files.nth(4)).toHaveText("unknown/Shop window.tif");
  await expect(files.nth(5)).toHaveText(/^1968/);
  await expect(page.locator("nav [data-lit]")).toHaveCount(5);
  await block(page).getByRole("button", { name: "Next" }).click();
  await expect(files.nth(0)).toHaveText(/^1968/);
});

test("No cell is named that nobody chose, and the other sheets stand above the grid", async ({ page }) => {
  await show(page, "sales");
  await expect(page.locator("[data-lit]").first()).toBeAttached();
  await expect(page.getByRole("gridcell", { name: "O-1187" })).toHaveAttribute("aria-selected", "false");
  await expect(page.locator('[role="gridcell"][aria-selected="true"], [role="grid"] td[aria-selected="true"]')).toHaveCount(0);
  await expect(page.getByText(/^Press a cell to see its formula/)).toBeVisible();
  const [sheets, grid] = [await page.getByRole("navigation", { name: "Sheets" }).boundingBox(), await page.getByRole("grid").boundingBox()];
  expect(sheets!.y).toBeLessThan(grid!.y);
  await block(page).getByRole("button", { name: "Show where" }).click();
  await expect(page.getByRole("gridcell", { name: "O-1187" })).toHaveAttribute("aria-selected", "true");
});

test("What the sheet cannot mark is told in words, and nothing offers to show it", async ({ page }) => {
  await changed(page, ({ outcome }) => {
    for (const spot of outcome!.digest.asks[0]!.spots) spot.version = 7;
  });
  await show(page, "cups");
  await expect(block(page).getByRole("button", { name: "Show where" })).toHaveCount(0);
  await expect(block(page)).toContainText("Where: ");
});

test("Somebody else was faster: the page says so, and goes to what is still open", async ({ page }) => {
  await show(page, "kitchen");
  await page.route("**/asks/*/answer", async (route) => {
    await route.fetch({ postData: { answer: 2 } });
    await route.continue();
  });
  await answers(page).nth(1).click();
  await expect(block(page).getByRole("alert")).toContainText("Mara Lindqvist has answered this already.");
  await expect(block(page).getByRole("heading")).toHaveText("How many of the 420 pupils will eat?");
});

test("Words that did not arrive are still there after a failure, a turn and a reload", async ({ page }) => {
  await show(page, "garden");
  await page.route("**/asks/*/answer", (route) => route.fulfill({ status: 500, json: { error: { code: "internal", message: "Dobby could not write this down." } } }));
  await block(page).getByRole("button", { name: "Another answer" }).click();
  await block(page).getByRole("textbox").fill("Nur mit Namen");
  await block(page).getByRole("button", { name: "Send this answer" }).click();
  await expect(block(page).getByRole("alert")).toBeVisible();
  await expect(block(page).getByRole("textbox")).toHaveValue("Nur mit Namen");
  await block(page).getByRole("button", { name: "Next" }).click();
  await block(page).getByRole("button", { name: "Next" }).click();
  await block(page).getByRole("button", { name: "Another answer" }).click();
  await expect(block(page).getByRole("textbox")).toHaveValue("Nur mit Namen");
  await page.reload();
  await block(page).getByRole("button", { name: "Another answer" }).click();
  await expect(block(page).getByRole("textbox")).toHaveValue("Nur mit Namen");
});
