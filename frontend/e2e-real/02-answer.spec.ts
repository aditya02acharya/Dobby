import { ANSWER_TITLE, QUESTION, clockNow, line, openPastJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

test("a question asked on the desk is answered on one slip, and can be watched meanwhile", async ({ page }) => {
  await page.goto("/");
  await line(page, 1).fill(QUESTION);
  await expect(page.getByRole("combobox", { name: "Model that does the work: Mock: Walkthrough" })).toBeVisible();
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\/job_/);

  // While it works: what it is doing, in words, and never a spinner.
  await expect(page.getByText(/^(Searching for|Opening|Reading Audit)/)).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(ANSWER_TITLE);
  const [, time] = /Asked for by you, (\d\d:\d\d)/.exec(await page.getByText(/Asked for by you/).innerText()) ?? [];
  expect(await clockNow(page)).toContain(time);

  // The answer in pencil while it is written: not saved, not checked.
  const pencil = page.locator("[data-drafting]");
  await expect(pencil).toContainText("104 electric buses");
  await expect(page.getByText("Being written now. Not saved, not checked.")).toBeVisible();

  // Then nothing of the job view is left: the question, the slip, two notes, a stamp and a cost.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(QUESTION);
  await expect(pencil).toHaveCount(0);
  await expect(page.getByText("Complete", { exact: true })).toBeVisible();
  await expect(page.getByText(/(\d+) of \1 checks passed/)).toBeVisible();
  await expect(page.getByText(/It took \d+ seconds and \$0\.\d\d/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Evidence" }).getByRole("article")).toHaveCount(2);
});

test("each claim of the answer opens the passage it rests on, and the source around it", async ({ page }) => {
  await openPastJob(page, ANSWER_TITLE);
  const evidence = page.getByRole("region", { name: "Evidence" });
  const first = evidence.getByRole("article").first();
  await expect(first).toContainText("Audit of the electric bus programme: summary");
  await expect(first).toContainText("On 30 September 2026 there were 104 electric buses in passenger service, 34% of the fleet of 310");
  await expect(first.getByText("Located")).toBeVisible();
  await expect(first.getByText("Exact")).toBeVisible();
  await expect(first.getByText("Judged by Mock: Walkthrough, which also wrote it")).toBeVisible();

  await page.getByRole("button", { name: /^Claim 2\./ }).click();
  await expect(page).toHaveURL(/claim=2/);
  const second = evidence.getByRole("article").nth(1);
  await expect(second).toContainText("We counted a bus as in passenger service");

  await second.getByRole("button", { name: "Read it in its place" }).click();
  const reader = page.getByRole("dialog", { name: "Audit of the electric bus programme: summary" });
  await expect(reader.getByRole("region", { name: "Text of the source" })).toContainText("We forecast a final cost of €217 million");
  await expect(reader.locator("mark[data-now]")).toContainText("We counted a bus as in passenger service");
  await page.keyboard.press("Escape");
  await expect(reader).toBeHidden();
});

test("the person's own judgement of an answer is kept", async ({ page }) => {
  await openPastJob(page, ANSWER_TITLE);
  await page.getByRole("button", { name: "Yes", exact: true }).click();
  await expect(page.getByText("You said this was right.")).toBeVisible();
  await page.reload();
  await expect(page.getByText("You said this was right.")).toBeVisible();
});
