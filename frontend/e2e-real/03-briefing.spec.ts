import type { Page } from "@playwright/test";
import { BRIEFING, BRIEFING_TITLE, line, openRunningJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

// One larger job, from the sheet it is asked on to the second version that passes its checks.
// The tests follow each other: each opens the job where the one before left it.

const INSTRUCTION = "Name Harrow Lane depot, where buses are parked.";
const brief = (page: Page) => page.getByRole("region", { name: /^What (you|was) asked for$/ });
const lines = (page: Page) => brief(page).getByRole("list", { name: "Lines", exact: true }).locator("> li");
const block = (page: Page) => page.locator("[data-here]");
const why = (page: Page) => page.getByRole("region", { name: "Why", exact: true });
const sheet = (page: Page) => page.getByRole("tabpanel", { name: "Briefing" });

test("a job asked for on the new-job sheet is watched while it reads, writes and stops to ask", async ({ page }) => {
  await page.goto("/new");
  await line(page, 1).focus();
  for (const [index, words] of BRIEFING.entries()) {
    if (index > 0) await page.keyboard.press("Enter");
    await page.keyboard.type(words);
  }
  await page.keyboard.press("Control+Enter");
  await expect(page).toHaveURL(/\/jobs\/job_/);

  // The request becomes a title and numbered lines, two of which nobody has said.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(BRIEFING_TITLE);
  await expect(lines(page)).toHaveCount(4);
  await expect(lines(page).filter({ hasText: "Dobby assumed" })).toHaveCount(2);

  // What it is doing, in words, and what it has read so far.
  await expect(page.getByText(/^(Searching for|Opening|Reading (Electric bus programme|Audit))/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^\d+ sources?$/ })).toBeVisible();

  // The briefing in pencil while it is written, and in ink once it is saved.
  await expect(page.locator("[data-drafting]")).toContainText("Electric buses in Velmora");
  await expect(page.getByText("Being written now. Not saved, not checked.")).toBeVisible();
  await expect(sheet(page).getByRole("heading", { name: "Why the two figures differ" })).toBeVisible();
  await expect(page.locator("[data-drafting]")).toHaveCount(0);

  // It stops for the two emails, and says that nothing goes on. One thing stands above the work at a time.
  await expect(page.getByText("Waiting", { exact: true })).toBeVisible();
  await expect(page.getByText("Nothing goes on until you answer.")).toBeVisible();
  await expect(block(page)).toContainText(/1 of \d/);
  await block(page).getByRole("button", { name: /^Or first/ }).click();
  await expect(block(page)).toContainText(/2 of \d/);
});

test("a statement says why it is so beside the words", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  await sheet(page).getByRole("button", { name: /^Statement 1\b/ }).click();
  await expect(page).toHaveURL(/claim=1/);
  await expect(why(page)).toContainText("Audit of the electric bus programme: summary");
  await expect(why(page)).toContainText("On 30 September 2026 there were 104 electric buses in passenger service, 34% of the fleet of 310");
  await expect(why(page)).toContainText("Nobody has judged this yet.");

  // A calculation shows its working, not a source.
  await sheet(page).getByRole("button", { name: /^Statement 4\b/ }).click();
  await expect(why(page)).toContainText("120 - 104 = 16");
});

test("two sources that disagree stand together, with what each says and how it was settled", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  await page.getByRole("button", { name: "2 sources" }).click();
  const disagreement = page.getByRole("region", { name: "Sources" }).getByRole("listitem").filter({ hasText: "different numbers of electric buses" });
  await expect(disagreement.getByRole("listitem")).toHaveText([/120 in service.*Electric bus programme/, /104 in passenger service.*Audit/]);
  await expect(disagreement).toContainText("The auditor's figure, because it says what it counts.");
});

test("a question is answered, an assumption confirmed and a line of the brief changed", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  const question = block(page).getByRole("heading", { name: "Should the briefing cover the cost of the programme as well?" });
  // Its place depends on what came first, so it is looked for.
  await expect(async () => {
    if (!(await question.isVisible())) await block(page).getByRole("button", { name: /^Or first/ }).click();
    await expect(question).toBeVisible({ timeout: 500 });
  }).toPass();
  await expect(block(page).getByRole("button", { name: /^Leaves out what the programme costs/ })).toContainText("Dobby assumed this");
  await page.getByRole("button", { name: "No, only the buses" }).click();
  await expect(page.getByRole("button", { name: "No, only the buses" })).toBeHidden();
  // The line that Dobby had assumed goes by the answer now.
  await expect(lines(page).filter({ hasText: "Leaves out what the programme costs" })).not.toContainText("Dobby assumed");

  const assumed = brief(page).getByRole("listitem").filter({ hasText: "Figures are those of 30 September 2026" });
  await assumed.getByRole("button", { name: /Figures are those/ }).click();
  await assumed.getByRole("button", { name: "That is right" }).click();
  await expect(assumed).not.toContainText("Dobby assumed");

  const length = brief(page).getByRole("listitem").filter({ hasText: "Stays under 400 words" });
  await length.getByRole("button", { name: /Stays under 400 words/ }).click();
  await length.getByRole("button", { name: "Correct it" }).click();
  await length.getByRole("textbox", { name: "In your words" }).fill("Stays under 350 words");
  await length.getByRole("button", { name: "Save this line" }).click();
  await expect(brief(page).getByRole("button", { name: /Stays under 350 words/ })).toBeVisible();

  await page.reload();
  await expect(lines(page)).toHaveCount(4);
  await expect(lines(page).filter({ hasText: "Stays under 350 words" })).toHaveCount(1);
  await expect(lines(page).filter({ hasText: "Dobby assumed" })).toHaveCount(0);
});

test("an instruction is received at once, and says what became of it", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  const instruct = page.getByRole("region", { name: "Tell Dobby" });
  await instruct.getByRole("textbox", { name: "What should be different?" }).fill(INSTRUCTION);
  await instruct.getByRole("button", { name: "Send", exact: true }).click();
  // It ends the list of what was asked for until Dobby has read it. Then it is kept below the field.
  await expect(brief(page).getByText(INSTRUCTION).or(instruct.getByText("One more thing was said")).first()).toBeVisible();
});

test("the spending limit is raised in the strip along the bottom", async ({ page, refusals }) => {
  refusals.expect(422, /\/limits$/);
  await openRunningJob(page, BRIEFING_TITLE);
  const limit = page.getByRole("textbox", { name: "Spending limit in dollars" });
  await expect(limit).toHaveValue("$5.00");
  await limit.fill("8");
  await limit.press("Enter");
  await expect(limit).toHaveValue("$8.00");
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Spending limit in dollars" })).toHaveValue("$8.00");

  // More than the organisation allows is refused, in the server's words, and the old limit stays.
  const again = page.getByRole("textbox", { name: "Spending limit in dollars" });
  await again.fill("900");
  await again.press("Enter");
  await expect(page.getByRole("region", { name: "Limits" }).getByRole("alert")).toContainText("$25");
});

test("an email outside the organisation is refused, with a word for Dobby", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("need you");
  const need = page.getByRole("main").locator("li, article, section").filter({ hasText: "newsdesk@courier-news.example" }).last();
  await need.getByRole("link", { name: "Read it and decide" }).click();
  await expect(page).toHaveURL(/\/approve\/act_/);

  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Email “Electric bus figures” to newsdesk@courier-news.example?");
  await expect(page.getByText("Outside your organisation").first()).toBeVisible();
  await expect(page.getByRole("region", { name: "What would leave" })).toContainText("104 on 30 September 2026");
  await expect(page.getByText("“The Courier reported on the programme and may want the figure.”")).toBeVisible();

  await page.getByRole("button", { name: "Do not send it" }).click();
  await page.getByRole("textbox", { name: "What should be different?" }).fill("Nothing goes to the press from here.");
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/decision"));
  await page.getByRole("button", { name: "Do not send it" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ approve: false, fingerprint: expect.stringMatching(/^[0-9a-f]{64}$/), guidance: "Nothing goes to the press from here." });
  await expect(page.getByRole("status").filter({ hasText: "refused this" })).toContainText("Nothing has been sent");
  await expect(page.getByText("You wrote: “Nothing goes to the press from here.”")).toBeVisible();
});

test("the other email is sent once, bound to exactly what was shown", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("main").getByRole("link", { name: "Read it and decide" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Email “Briefing: electric buses in passenger service” to clerk@council.velmora.example?");
  await expect(page.getByText("Outside your organisation")).toHaveCount(0);
  const [, job = "", action = ""] = /\/jobs\/([^/]+)\/approve\/([^/?]+)/.exec(page.url()) ?? [];
  const detail = (await (await page.request.get(`/api/jobs/${job}`)).json()) as { actions: { id: string; fingerprint: string }[] };

  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/decision"));
  await page.getByRole("button", { name: "Send this email once" }).click();
  const decision = (await sent).postDataJSON() as { approve: boolean; fingerprint: string };
  expect(decision.approve).toBe(true);
  expect(decision.fingerprint).toBe(detail.actions.find(({ id }) => id === action)!.fingerprint);

  await expect(page.getByRole("status").filter({ hasText: "Sent once, and confirmed." })).toBeVisible();
  await expect(page.getByText(/mail accepted the message for clerk@council\.velmora\.example/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Send this email once" })).toHaveCount(0);
});

test("the job goes on, follows the instruction in a second version and passes its checks", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  await expect(page.getByText("Complete", { exact: true })).toBeVisible({ timeout: 180_000 });
  await page.getByText("One more thing was said").click();
  await expect(page.getByText(/^Dobby read it, \d\d:\d\d/)).toBeVisible();

  // The newest version is on the sheet, and what changed since the first can be set beside it.
  await expect(sheet(page)).toContainText("Harrow Lane depot");
  await page.getByRole("button", { name: "Version 2", exact: true }).click();
  await page.getByRole("button", { name: "What changed since version 1" }).click();
  await expect(page).toHaveURL(/compare=1/);
  // The panel is gone, and not only the button in it that turned into another.
  await expect(page.getByRole("button", { name: "Stop comparing" })).toBeHidden();
  await expect(sheet(page).locator("ins")).toContainText("Harrow Lane depot");
  await page.getByRole("button", { name: "Version 2", exact: true }).click();
  await page.getByRole("button", { name: "Stop comparing" }).click();
  await expect(sheet(page).locator("ins")).toHaveCount(0);

  // Every statement was judged by the reviewer, and it is said to whoever asks.
  await sheet(page).getByRole("button", { name: /^Statement 1\b/ }).click();
  await expect(why(page).getByRole("term").filter({ hasText: "Checked" })).toBeVisible();
  await expect(why(page)).not.toContainText("Nobody has judged this yet.");
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(page.getByRole("region", { name: "Every check" })).toBeVisible();
});
