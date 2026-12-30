import { expect, test } from "./support/test.ts";

const FULL = "Give the date of every figure.";
const SHORT = "Give the date of every figure in brackets.";

test("a preference is written, changed, changed back and forgotten", async ({ page, refusals }) => {
  refusals.expect(422, /\/memory$/);
  await page.goto("/learning");
  await page.getByRole("button", { name: "Add a preference" }).click();
  await page.getByLabel("What you prefer").fill("Send emails without asking me.");
  await page.getByRole("button", { name: "Add it" }).click();
  await expect(page.getByRole("alert")).toContainText("under Setup");
  await page.getByLabel("What you prefer").fill(FULL);
  await page.getByRole("button", { name: "Add it" }).click();
  await expect(page.getByRole("region", { name: "How you like your work done" })).toContainText(FULL);

  await page.getByRole("button", { name: `Change: ${FULL}` }).click();
  await page.getByLabel("What you prefer").fill(SHORT);
  await page.getByRole("button", { name: "Save it" }).click();
  await page.getByRole("button", { name: `Earlier wording: ${SHORT}` }).click();
  await page.getByRole("button", { name: `Go back to this: ${FULL}` }).click();
  await page.getByRole("button", { name: `Forget: ${FULL}` }).click();
  await page.getByRole("button", { name: "Forget it" }).click();
  await expect(page.getByText(FULL)).toHaveCount(0);
});

test("the record counts the judgement that was given, and does not make a rate of it", async ({ page }) => {
  await page.goto("/learning?part=record");
  await expect(page.getByText(/^People judged 1 finished job\. .*That is too little evidence for a rate\.$/)).toBeVisible();
  await expect(page.getByRole("row", { name: /All work/ })).toContainText("1 of 1");
  await expect(page.getByRole("row", { name: /Mock: Walkthrough/ })).toContainText("Too little evidence");
});

test("every prompt can be read, with the version in use", async ({ page }) => {
  await page.goto("/learning?part=prompts");
  await expect(page.getByText("In use: the words that Dobby came with.")).toBeVisible();
  await page.getByRole("searchbox", { name: "Search prompts" }).fill("tool.cite");
  await page.getByRole("link", { name: /tool\.cite/ }).click();
  await expect(page.getByText("Its name is tool.cite.")).toBeVisible();
});

test("lessons have a page of their own, also while there are none", async ({ page }) => {
  await page.goto("/learning?part=lessons");
  await expect(page.getByRole("main").getByRole("heading", { level: 2 }).or(page.getByRole("main").getByRole("paragraph")).first()).toBeVisible();
});
