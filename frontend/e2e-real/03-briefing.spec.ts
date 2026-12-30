import type { Page } from "@playwright/test";
import { BRIEFING, BRIEFING_TITLE, line, openRunningJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

// One larger job, from the sheet it is asked on to the second version that passes its checks.
// The tests follow each other: each opens the job where the one before left it.

const INSTRUCTION = "Name Harrow Lane depot, where buses are parked.";
const brief = (page: Page) => page.getByRole("region", { name: "Brief", exact: true });
const lines = (page: Page) => brief(page).getByRole("list", { name: "Lines of the brief" }).locator("> li");
const evidence = (page: Page) => page.getByRole("region", { name: "Evidence" });
const sheet = (page: Page) => page.getByRole("tabpanel", { name: "Briefing" });

test("a job asked for on the new-job sheet is watched while it reads, writes and stops to ask", async ({ page }) => {
  await page.goto("/new");
  await line(page, 1).focus();
  for (const [index, words] of BRIEFING.entries()) {
    if (index > 0) await page.keyboard.press("Enter");
    await page.keyboard.type(words);
  }
  await expect(page.getByText(/^3 requirements/)).toBeVisible();
  await page.keyboard.press("Control+Enter");
  await expect(page).toHaveURL(/\/jobs\/job_/);

  // The request becomes a title and numbered lines, one of them an assumption.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(BRIEFING_TITLE);
  await expect(lines(page)).toHaveCount(3);
  await expect(lines(page).filter({ hasText: "Dobby assumed" })).toHaveCount(1);

  // What it is doing, in words, and what it has read so far.
  await expect(page.getByText(/^(Searching for|Opening|Reading (Electric bus programme|Audit))/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Read so far" }).getByRole("button", { name: "Electric bus programme" })).toBeVisible();
  await expect(evidence(page).getByRole("article")).toHaveCount(4);

  // The briefing in pencil while it is written, and in ink once it is saved.
  await expect(page.locator("[data-drafting]")).toContainText("Electric buses in Velmora");
  await expect(page.getByText("Being written now. Not saved, not checked.")).toBeVisible();
  await expect(sheet(page).getByRole("heading", { name: "Why the two figures differ" })).toBeVisible();
  await expect(page.locator("[data-drafting]")).toHaveCount(0);

  // It stops for the two emails, and says what would come of stopping now.
  await expect(page.getByText("Waiting for your approval")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Not finished: \d+ to run$/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /^If it stopped now: partial, \d+ gaps$/ })).toBeVisible();
  await expect(brief(page).getByRole("link", { name: "Read it and decide" })).toHaveCount(2);
});

test("a claim opens its evidence beside the words it stands behind", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  await sheet(page).getByRole("button", { name: /^Claim 1\./ }).click();
  await expect(page).toHaveURL(/claim=1/);
  const note = evidence(page).getByRole("article").filter({ hasText: "Located" }).first();
  await expect(note).toContainText("Audit of the electric bus programme: summary");
  await expect(note).toContainText("On 30 September 2026 there were 104 electric buses in passenger service, 34% of the fleet of 310");
  await expect(note.getByText("Not judged yet")).toBeVisible();

  // A calculation shows its working and what it follows from, not a source.
  await sheet(page).getByRole("button", { name: /^Claim 4\./ }).click();
  const sum = evidence(page).getByRole("article").filter({ hasText: "Worked out from 3 and 1" });
  await expect(sum).toContainText("120 - 104 = 16");
  await expect(sum).toContainText("The working adds up");

  // The two sources that disagree are set side by side under the brief.
  const disagreement = brief(page).getByRole("table", { name: /different numbers of electric buses/ });
  await expect(disagreement.getByRole("row")).toHaveText([/Who\s*Says/, /Electric bus programme.*120 in service/, /Audit.*104 in passenger service/]);
});

test("a question is answered, an assumption confirmed and a line of the brief changed", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  const question = brief(page).getByRole("region", { name: "Should the briefing cover the cost of the programme as well?" });
  await expect(question).toContainText("Until you answer, Dobby works with No, only the number of buses.");
  await question.getByRole("button", { name: "No, only the buses" }).click();
  await expect(question).toBeHidden();
  await brief(page).getByText("1 question answered").click();
  await expect(brief(page).getByText("No, only the buses")).toBeVisible();

  const assumed = brief(page).getByRole("listitem").filter({ hasText: "Figures are those of 30 September 2026" });
  await assumed.getByRole("button", { name: "Confirm" }).click();
  await expect(assumed).not.toContainText("Dobby assumed");

  const length = brief(page).getByRole("listitem").filter({ hasText: "Stays under 400 words" });
  await length.getByRole("button", { name: /Stays under 400 words/ }).click();
  await length.getByRole("button", { name: "Change this line" }).click();
  await length.getByRole("textbox", { name: "In your words" }).fill("Stays under 350 words");
  await length.getByRole("button", { name: "Save this line" }).click();
  await expect(brief(page).getByRole("button", { name: /Stays under 350 words/ })).toBeVisible();

  await page.reload();
  await expect(lines(page)).toHaveCount(3);
  await expect(lines(page).filter({ hasText: "Stays under 350 words" })).toHaveCount(1);
  await expect(lines(page).filter({ hasText: "Dobby assumed" })).toHaveCount(0);
});

test("an instruction is received at once, and says what became of it", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  const instruct = page.getByRole("region", { name: "Instruct" });
  await instruct.getByRole("textbox", { name: "What should Dobby do differently?" }).fill(INSTRUCTION);
  await instruct.getByRole("button", { name: "Send this instruction" }).click();
  // While it waits for a person there is no step to wait for, so it is taken in at once.
  const told = instruct.getByRole("status").getByRole("listitem");
  await expect(told).toContainText(INSTRUCTION);
  await expect(told).toContainText(/Received, for after this step|Applied at step \d+/);
});

test("the spending limit is raised in the strip along the bottom", async ({ page }) => {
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
  await expect(page.getByText(/Fingerprint [0-9a-f]{4} [0-9a-f]{4}/)).toBeVisible();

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
  const shown = (await page.getByText(/Fingerprint [0-9a-f]{4} [0-9a-f]{4}/).innerText()).replace(/\W|Fingerprint/g, "");

  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/decision"));
  await page.getByRole("button", { name: "Send this email once" }).click();
  const decision = (await sent).postDataJSON() as { approve: boolean; fingerprint: string };
  expect(decision.approve).toBe(true);
  expect(decision.fingerprint.startsWith(shown)).toBe(true);

  await expect(page.getByRole("status").filter({ hasText: "Sent once, and confirmed." })).toBeVisible();
  await expect(page.getByText(/mail accepted the message for clerk@council\.velmora\.example/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Send this email once" })).toHaveCount(0);
});

test("the job goes on, follows the instruction in a second version and passes its checks", async ({ page }) => {
  await openRunningJob(page, BRIEFING_TITLE);
  await expect(page.getByRole("button", { name: "Complete", exact: true })).toBeVisible({ timeout: 180_000 });
  await expect(page.getByText(/Applied at step \d+/)).toBeVisible();

  // The newest version is on the sheet, and what changed since the first can be set beside it.
  await expect(sheet(page)).toContainText("Harrow Lane depot");
  await expect(page.getByRole("combobox", { name: "Version" })).toContainText("Version 2");
  await page.getByRole("button", { name: "Changes since version 1" }).click();
  await expect(page).toHaveURL(/compare=1/);
  await expect(sheet(page).locator("ins")).toContainText("Harrow Lane depot");
  await page.getByRole("button", { name: "Stop comparing" }).click();
  await expect(sheet(page).locator("ins")).toHaveCount(0);

  // Every claim was judged by the reviewer, and the marks say so.
  await sheet(page).getByRole("button", { name: /^Claim 1\./ }).click();
  await expect(evidence(page).getByRole("article").filter({ hasText: "Judged by" })).toContainText("Supports the claimYes");
  await page.getByRole("button", { name: "Complete", exact: true }).click();
  await expect(page.getByText("Every check that has to pass has passed, or was accepted by a person.")).toBeVisible();
});
