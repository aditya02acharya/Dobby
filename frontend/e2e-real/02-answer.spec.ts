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

  // Then nothing of the job view is left: the question, the slip, and one line of when and how much.
  // A stamp or a count would say that all is as it should be, which silence says already.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(QUESTION);
  await expect(pencil).toHaveCount(0);
  await expect(page.getByText(/\$0\.\d\d/).first()).toBeVisible();
  await expect(page.getByText(/checks passed/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Statement \d\./ })).toHaveCount(2);
});

test("each statement of the answer says what it rests on, and leads to the source around it", async ({ page }) => {
  await openPastJob(page, ANSWER_TITLE);
  const why = page.getByRole("region", { name: "Why", exact: true });
  await page.getByRole("button", { name: /^Statement 1\./ }).click();
  await expect(why).toContainText("Audit of the electric bus programme: summary");
  await expect(why).toContainText("On 30 September 2026 there were 104 electric buses in passenger service, 34% of the fleet of 310");
  await expect(why.getByRole("term").filter({ hasText: "Checked" })).toBeVisible();
  await expect(why).toContainText("Mock: Walkthrough");

  await page.getByRole("button", { name: /^Statement 2\./ }).click();
  await expect(page).toHaveURL(/claim=2/);
  await expect(why).toContainText("We counted a bus as in passenger service");

  await why.getByRole("button", { name: "Audit of the electric bus programme: summary" }).first().click();
  const reader = page.getByRole("dialog", { name: "Audit of the electric bus programme: summary" });
  await expect(reader.getByRole("region", { name: "Text of the source" })).toContainText("We forecast a final cost of €217 million");
  await expect(reader.locator("mark").first()).toContainText("We counted a bus as in passenger service");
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
