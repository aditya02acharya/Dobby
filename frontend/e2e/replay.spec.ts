import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const went = (page: Page, job: string, { at, theme = "light" }: { at?: number; theme?: "light" | "dark" } = {}) =>
  open(page, `/jobs/${job}/replay${at === undefined ? "" : `?at=${at}`}`, { scenario: "courses", theme });
const record = (page: Page) => page.getByRole("region", { name: "Why it is so" });

for (const theme of ["light", "dark"] as const) {
  for (const job of ["went_research", "went_kinds", "went_talk", "went_rounds", "went_waits", "went_now", "went_back", "went_short", "went_answer"]) {
    test(`${job} is sound, ${theme}`, async ({ page }) => {
      await went(page, job, { theme });
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("How it went");
      await expect(page.getByText(job === "went_answer" ? /done in one go/ : /asked/).first()).toBeVisible();
      await accessible(page);
      await fits(page);
    });
  }
}

test("each version stands between what went into it and what was found on it", async ({ page }) => {
  await went(page, "went_research");
  const [first, second] = [page.getByRole("listitem").filter({ has: page.getByRole("button", { name: /^Version 1/ }) }), page.getByRole("listitem").filter({ has: page.getByRole("button", { name: /^Version 2/ }) })];
  await expect(first).toContainText("Compare the ways to heat the museum without gas");
  await expect(first).toContainText("Read 40 sourcesWith six assistants");
  await expect(first).toContainText("Checked for 25 min");
  await expect(first).toContainText("Still in the text: “TODO”.Passed on version 2");
  await expect(second.getByRole("deletion").first()).toContainText("TODO: say which grant fits");
  await expect(second).toContainText("1 of 41 paragraphs changed");
  await expect(second).toContainText("Still: 2 statements of 40 not supported.");
  await expect(page.getByText("08:41, 41 min after it began")).toBeVisible();
  // How it came out stands at the head, so that nobody has to scroll for it, and once.
  await expect(page.getByRole("banner").or(page.locator("main header")).getByText("Partial", { exact: true })).toBeInViewport();
  await expect(page.getByText("Partial", { exact: true })).toHaveCount(1);
});

test("who read what is one press away, and only who gave up is told before", async ({ page }) => {
  await went(page, "went_research");
  await expect(page.getByRole("button", { name: /What it costs to run\s*Gave up/ })).toBeVisible();
  await expect(page.getByText("How loud it is", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: /^Read 40 sources/ }).click();
  await expect(record(page)).toContainText("How loud it is");
  await expect(record(page).getByRole("button", { name: "How loud it is, page 7" })).toBeVisible();
  await accessible(page);
  await fits(page);
});

test("a version leads to the work as it was, by keyboard alone, and closing gives the focus back", async ({ page }) => {
  await went(page, "went_research");
  const version = page.getByRole("button", { name: /^Version 1/ });
  await version.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/at=\d+/);
  await record(page).getByRole("button", { name: "Close" }).focus();
  await page.keyboard.press("Enter");
  await expect(record(page)).toHaveCount(0);
  await expect(version).toBeFocused();
  await page.keyboard.press("Enter");
  await page.reload();
  await expect(version).toHaveAttribute("aria-expanded", "true");
  await record(page).getByRole("link", { name: "Open version 1" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/version=1/);
  await expect(page.getByRole("tabpanel")).toContainText("TODO: say which grant fits.");
});

test("a workbook, slides and a picture are shown as what they are", async ({ page }) => {
  await went(page, "went_kinds");
  await expect(page.getByRole("button", { name: /^Costs, version 1/ })).toContainText("Running costs of the depots");
  await expect(page.getByRole("button", { name: /^Costs, version 1/ })).toContainText("The first of 2 sheets");
  await expect(page.getByRole("button", { name: /^Costs, version 2/ })).toContainText("2 of 18 cells changed");
  await page.getByRole("button", { name: /^Board, version 2/ }).scrollIntoViewIfNeeded();
  await expect(page.getByRole("button", { name: /^Board, version 1/ }).locator("img")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Board, version 2/ }).getByRole("insertion")).toHaveText("£2,904");
  await expect(page.getByRole("button", { name: /^Depots, version 2/ }).locator("img")).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText("<svg");
});

test("a long round is told in three, and in full to whoever asks", async ({ page }) => {
  await went(page, "went_talk");
  const middle = page.getByRole("listitem").filter({ has: page.getByRole("button", { name: /^Versions 2 to 8/ }) });
  await expect(middle).toContainText("It runs on to a second page.Passed on version 7");
  // The one that passed later is not one of the others.
  await expect(middle).not.toContainText("other passed");
  await expect(middle).not.toContainText("Shorter. It has to fit on one page.");
  await middle.getByRole("button", { name: "Show 3 more" }).click();
  await expect(middle).toContainText("Shorter. It has to fit on one page.");
  // The stamp says the status. A headline that only begins with the same word is whole.
  await expect(page.getByText("Complete sentences, on one page.")).toBeVisible();
  await page.getByRole("button", { name: "7 steps drawn as one. Show each" }).click();
  await expect(page.getByRole("button", { name: /^Version \d/ })).toHaveCount(9);
});

test("of many rounds the older ones are a line, and each can be opened", async ({ page }) => {
  await went(page, "went_rounds");
  await expect(page.getByRole("region", { name: /^Round \d/ })).toHaveCount(5);
  await expect(page.getByText("Rounds 1 to 7")).toBeVisible();
  await page.getByRole("button", { name: "Show in full of round 9" }).click();
  await expect(page.getByRole("region", { name: "Round 9" }).getByRole("button", { name: /^Version (9|10)/ })).toHaveCount(2);
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await expect(page.getByRole("region", { name: /^Round \d/ })).toHaveCount(12);
  await fits(page);
});

test("an address that points into an older round leads there", async ({ page }) => {
  await went(page, "went_rounds", { at: 3 });
  await expect(page.getByRole("region", { name: "Round 1", exact: true })).toContainText("Version 1");
  await expect(record(page)).toBeInViewport();
});

test("an entry chosen at the end opens an older round, which stays when its record is closed", async ({ page }) => {
  await went(page, "went_rounds");
  await page.getByRole("button", { name: "The whole record, entry by entry" }).click();
  await page.getByRole("list", { name: "Entries of the record" }).getByRole("button").nth(3).click();
  await expect(record(page)).toBeInViewport();
  await record(page).getByRole("button", { name: "Close" }).click();
  await expect(record(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Round 1", exact: true }).getByRole("button").nth(1)).toBeFocused();
});

test("a pause, words taken back, a way back and a question left open are told as that", async ({ page }) => {
  await went(page, "went_back");
  const [first, dropped, back] = [1, 2, 3].map((number) => page.getByRole("region", { name: `Round ${number}`, exact: true }));
  await expect(first!).toContainText("2 days 3 h paused by you");
  await expect(first!).toContainText(/You said, 1 December, \d\d:06Print it in blue.You took it back, 1 December, \d\d:06/);
  await expect(first!).toContainText("“Ines” is not a full name.Passed, 3 December, ");
  // Of versions told as one it is only the last that brought nothing new.
  await expect(dropped!).toContainText("Thou shalt not");
  await expect(dropped!).toContainText("Version 4 is the same as version 2");
  await page.getByRole("button", { name: "Show in full of round 2" }).click();
  // What a rewritten file says now, and not what went.
  await expect(dropped!.getByRole("insertion").first()).toHaveText("Thou shalt not");
  await expect(back!).toContainText(/You, \d\d:\d\dWent back to how it was after round 1\./);
  await expect(back!).toContainText("The same as version 4");
  await expect(back!).toContainText("20 h waiting for an answer");
  await expect(back!).toContainText("Dobby asked, and nobody answeredWhich day is the workshop cleaned?");
  await page.getByRole("button", { name: "Show in full of round 1" }).click();
  await expect(first!).toContainText("1 of 8 paragraphs changed");
});

test("a table in a text and a long heading in a workbook can be read", async ({ page }) => {
  await went(page, "went_back");
  await page.getByRole("button", { name: "Show in full of round 1" }).click();
  await expect(page.getByRole("main")).not.toContainText("|");
  await went(page, "went_kinds");
  const cut = await page.getByRole("button", { name: /^Costs, version 1/ }).locator("[data-number]").evaluateAll((cells) => cells.filter((each) => each.scrollWidth > each.clientWidth).length);
  expect(cut).toBe(0);
});

test("a wait breaks the line, in words and with what it was for", async ({ page }) => {
  await went(page, "went_waits");
  await expect(page.getByText("3 days 4 h waiting for your decision")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Order one P-80 pump/ })).toContainText("Refused by you");
  await page.getByRole("button", { name: "Show 2 more" }).click();
  await expect(page.getByRole("button", { name: /^Cancel the old order/ })).toContainText("Approved by you. Done, and confirmed");
});

test("a job at work says so, and what nobody has read yet", async ({ page }) => {
  await went(page, "went_now");
  await expect(page.getByText("Still at work, 40 min so far")).toBeVisible();
  await expect(page.getByText("Waiting for the three assistants to read it")).toBeVisible();
  // Of what it assumed the rest is one press away, and never what it reads or what somebody said.
  await expect(page.getByText("Read 12 sources so far")).toBeVisible();
  await expect(page.getByText("Each stop gets a roof of its own.")).toHaveCount(0);
  await page.getByRole("button", { name: "Show 2 more" }).click();
  await expect(page.getByText("Each stop gets a roof of its own.")).toBeVisible();
});

test("what fell short says what it was and why", async ({ page }) => {
  await went(page, "went_short");
  const main = page.getByRole("main");
  await expect(main).toContainText("What about people who are away?Dobby assumedThey only get the notice at the door.");
  await expect(main).toContainText("Sources disagree: 4 January or 11 JanuaryWhen the works on Harle Road begin.Settled: The later plan replaces the earlier one.");
  await expect(page.getByRole("button", { name: "Dobby got stuck here" })).toBeVisible();
  await expect(main).toContainText("ShopsNo number to ring.Passed on version 2");
  await expect(main.getByText("Could not be checked: Every resident can read it")).toHaveCount(1);
  await expect(page.getByRole("button", { name: /^Send the notice/ })).toContainText("Approved by you. Did not happenThe mail server refused the address.");
  await expect(main.getByText("Not checked", { exact: true })).toHaveCount(1);
  await page.getByRole("button", { name: /^Could not be checked/ }).click();
  await expect(record(page)).toBeVisible();
});

test("a job that has left no entry for long says since when", async ({ page }) => {
  await went(page, "went_now");
  await expect(page.getByText(/so far\. Nothing recorded since \d\d:\d\d/)).toBeVisible();
});

test("the whole record is at the end for whoever asks", async ({ page }) => {
  await open(page, "/jobs/job_depot/replay");
  await expect(page.getByRole("button", { name: /Dobby paid \$/ })).toHaveCount(0);
  await page.getByRole("button", { name: "The whole record, entry by entry" }).click();
  const entries = page.getByRole("list", { name: "Entries of the record" });
  await expect(entries.getByRole("button", { name: /Dobby paid \$/ }).first()).toBeVisible();
  await entries.getByRole("button", { name: /Dobby read “Vehicle delivery schedule”/ }).click();
  await expect(record(page).getByRole("heading", { name: "Dobby read “Vehicle delivery schedule”." })).toBeInViewport();
});

test("a guess is written as one", async ({ page }) => {
  test.skip(isPhone(page), "The colour is the same on a phone.");
  await went(page, "went_research");
  await expect(page.getByText("The annex is not part of it.")).toHaveAttribute("data-by", "dobby");
});
