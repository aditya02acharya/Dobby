import { expect, test } from "@playwright/test";
import type { JobDetail } from "@/api/contract";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const LETTER = "/jobs/job_letters/approve/act_letter_2";
const outside = (id: string) => `/jobs/job_outside/approve/${id}`;

/** On a phone the margins are panels, opened from the bar at the foot. */
async function show(page: Parameters<typeof open>[0], part: RegExp): Promise<void> {
  if (isPhone(page)) await page.getByRole("navigation", { name: "Parts of this decision" }).getByRole("button", { name: part }).click();
}

test("a changed email shows its changes first, and exactly what leaves once it is approved", async ({ page }) => {
  await open(page, LETTER);
  await expect(page.getByRole("tab", { name: "Changes since you approved it" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("article").locator("ins")).toHaveCount(3);
  await expect(page.getByText("This is exactly what would leave.")).toHaveCount(0);

  await show(page, /Decide/);
  await page.getByRole("button", { name: "Send this email once" }).click();
  await expect(page.getByText("You approved this at 10:40.")).toBeVisible();
  await expect(page.getByRole("tab", { name: "Exactly as" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("article").locator("ins, del")).toHaveCount(0);
  await expect(page.getByText("Sent once, and confirmed.").first()).toBeVisible({ timeout: 5_000 });
  await accessible(page);
});

test("a change in the list leads to its place in the text", async ({ page }) => {
  await open(page, LETTER);
  await show(page, /4 changes/);
  await page.getByRole("button", { name: "Change 3: In the text" }).click();
  await expect(page.getByRole("article").locator("[data-change='3']")).toBeFocused();
  await expect(page.getByRole("article").locator("[data-change='3']")).toBeInViewport();
});

test("an email can be declined with a word about what should be different", async ({ page }) => {
  await open(page, LETTER);
  await show(page, /Decide/);
  await page.getByRole("button", { name: "Do not send it" }).click();
  await page.getByRole("textbox", { name: "What should be different?" }).fill("Do not attach the schedule.");
  await accessible(page);
  await page.getByRole("button", { name: "Do not send it" }).click();
  await expect(page.getByText("You refused this at 10:40. Nothing has been sent.")).toBeVisible();
  await expect(page.getByText("You wrote: “Do not attach the schedule.”")).toBeVisible();
});

test("what was sent or refused is no longer named as what would leave", async ({ page }) => {
  await open(page, "/jobs/job_outside", { scenario: "approvals" });
  const actions = ((await (await page.request.get("/api/jobs/job_outside")).json()) as JobDetail).actions;
  for (const status of ["confirmed", "denied"]) {
    await page.goto(`/jobs/job_outside/approve/${actions.find((each) => each.status === status)!.id}`);
    await expect(page.getByRole("region", { name: /^Exactly as / })).toBeVisible();
    await expect(page.getByRole("region", { name: "What would leave" })).toHaveCount(0);
  }
});

test("a decision on something that changed meanwhile is refused, and leads to the newer version", async ({ page }) => {
  await open(page, outside("act_overtaken"), { scenario: "approvals" });
  await show(page, /Decide/);
  await page.getByRole("button", { name: "Make this change once" }).click();
  await expect(page.getByRole("alert")).toContainText("A newer version took the place of this one.");
  await expect(page.getByText("This changed while you were reading it.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Make this change once" })).toBeHidden();
  await page.getByRole("link", { name: "Read the newer version" }).click();
  await expect(page).toHaveURL(/act_overtaking/);
  await expect(page.getByRole("tab", { name: "Changes since the last version" })).toBeVisible();
  await show(page, /Decide/);
  await expect(page.getByRole("button", { name: "Make this change once" })).toBeEnabled();
});

test("an uncertain outcome is a question with two equal answers", async ({ page }) => {
  await open(page, "/jobs/job_fire_doors/approve/act_doors");
  await show(page, /Did it arrive/);
  await expect(page.getByText("Did it arrive?").filter({ visible: true }).first()).toBeVisible();
  const [yes, no] = [page.getByRole("button", { name: "It arrived" }), page.getByRole("button", { name: "It did not arrive" })];
  const colour = (button: typeof yes) => button.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(await colour(yes)).toBe(await colour(no));
  await no.click();
  await expect(page.getByText("It did not happen. Nothing has been sent.").first()).toBeVisible();
});

test("a phone shows where it goes and what changed directly above the button", async ({ page }) => {
  test.skip(!isPhone(page), "Wider windows show the terms beside the content.");
  await open(page, `${LETTER}?panel=decide`);
  const button = (await page.getByRole("button", { name: "Send this email once" }).boundingBox())!;
  const changes = (await page.getByText("4 changes since the last version").boundingBox())!;
  const destination = (await page.getByRole("region", { name: "Decide" }).getByText("Outside your organisation").boundingBox())!;
  expect(destination.y).toBeLessThan(changes.y);
  expect(button.y - (changes.y + changes.height)).toBeLessThan(32);
});

const every = ["lookalike", "request", "call", "refused", "reworked", "approved", "executing", "confirmed", "allowed", "failed", "unknown", "limits", "expired", "unused"];

/** On a phone each part covers the content, and is a page to check of its own. */
const parts = ["terms", "changes", "decide"] as const;

for (const theme of ["light", "dark"] as const) {
  for (const part of parts) {
    test(`every kind and state is accessible and fits, ${theme}, with its ${part}`, async ({ page }) => {
      test.skip(!isPhone(page) && part !== "terms", "Wider windows show all parts at once.");
      test.slow();
      for (const name of every) {
        await open(page, `${outside(`act_${name}`)}?panel=${part}`, { scenario: "approvals", theme });
        await expect(page.getByRole("article")).toBeVisible();
        await accessible(page);
        await fits(page);
      }
    });
  }
}

test("the left column holds only what the letter does not say, and its file opens from the letter", async ({ page }) => {
  await open(page, LETTER);
  await show(page, /Terms/);
  await expect(page.getByText("Outside your organisation").filter({ visible: true })).toHaveCount(1);
  await expect(page.getByRole("term").filter({ hasText: /^(Action|Change)$/ })).toHaveCount(0);
  await expect(page.getByText(/Fingerprint|Nothing has been sent|Worked out by code/)).toHaveCount(0);
  await open(page, `${LETTER}?view=sent`);
  await expect(page.getByRole("article").getByRole("link", { name: "Site load schedule.pdf" })).toHaveAttribute("href", /\/deliverables\/del_letter\/versions\/2\/download/);
});

test("whether something arrived is asked with the letter and two answers, and nothing else", async ({ page }) => {
  await open(page, "/jobs/job_fire_doors/approve/act_doors?panel=decide");
  await expect(page.getByText("Did it arrive?").filter({ visible: true }).first()).toBeVisible();
  await expect(page.getByRole("article")).toContainText("The summary is attached.");
  await expect(page.getByText(/What was agreed|Why it had to ask/)).toHaveCount(0);
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^It (arrived|did not arrive)$/ })).toHaveCount(2);
});
