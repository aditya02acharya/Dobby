import { ANSWER_TITLE, QUESTION, clockNow, line, openPastJob } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

test("a question asked on the desk is answered on one slip, and can be watched meanwhile", async ({ page }) => {
  await page.goto("/");
  await line(page, 1).fill(QUESTION);
  await expect(page.getByText(/^Mock: Walkthrough does the work, for up to \$\d/)).toBeVisible();
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\/job_/);

  // While it works: what it is doing, in words, and never a spinner.
  await expect(page.getByText(/^(Searching for|Opening|Reading Audit)/)).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(ANSWER_TITLE);

  // The answer in pencil while it is written: not saved, not checked.
  const pencil = page.locator("[data-drafting]");
  await expect(pencil).toContainText("104 electric buses");
  await expect(page.getByText("Being written now. Not saved, not checked.")).toBeVisible();

  // Then nothing of the job view is left but the question and the slip.
  // A stamp or a count would say that all is as it should be, which silence says already.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(QUESTION);
  await expect(pencil).toHaveCount(0);
  await expect(page.getByText(/checks passed/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Statement \d\b/ })).toHaveCount(2);
  await page.getByRole("button", { name: "Details", exact: true }).click();
  const ended = await page.getByText(/^Finished .* for \$0\.\d\d\.$/).innerText();
  expect(await clockNow(page)).toContain(/\d\d:\d\d/.exec(ended)?.[0]);
});

test("each statement of the answer says what it rests on, and leads to the source around it", async ({ page }) => {
  await openPastJob(page, ANSWER_TITLE);
  const why = page.getByRole("region", { name: "Why it is so" });
  await page.getByRole("button", { name: /^Statement 1\b/ }).click();
  await expect(why).toContainText("Audit of the electric bus programme: summary");
  await expect(why).toContainText("On 30 September 2026 there were 104 electric buses in passenger service, 34% of the fleet of 310");
  await expect(why.getByRole("term").filter({ hasText: "Checked" })).toBeVisible();
  await expect(why).toContainText("Mock: Walkthrough");

  await page.getByRole("button", { name: /^Statement 2\b/ }).click();
  await expect(page).toHaveURL(/claim=2/);
  await expect(why).toContainText("We counted a bus as in passenger service");

  await why.getByRole("button", { name: "Audit of the electric bus programme: summary" }).first().click();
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
