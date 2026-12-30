import { expect, test } from "./support/test.ts";

const FULL = "Give the date of every figure.";
const SHORT = "Give the date of every figure in brackets.";

test("a sentence is kept, changed, changed back and forgotten", async ({ page, refusals }) => {
  refusals.expect(422, /\/kept$/);
  await page.goto("/learning");
  await page.getByRole("button", { name: "Add a sentence" }).click();
  const field = page.getByRole("textbox", { name: "What later jobs should go by" });
  await field.fill("The key is sk-ant-api03-Abcdefghijklmnopqrstuvwxyz0123456789AbCdEfGh");
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(page.getByRole("alert")).toContainText("Leave it out");
  await field.fill(FULL);
  await page.getByRole("button", { name: "Keep it" }).click();
  await expect(page.getByRole("region", { name: "Yours" })).toContainText(FULL);

  await page.getByRole("button", { name: `Change: ${FULL}` }).click();
  await field.fill(SHORT);
  await page.getByRole("button", { name: "Save it" }).click();
  await page.getByRole("button", { name: `Change: ${SHORT}` }).click();
  await page.getByRole("button", { name: `Go back to this: ${FULL}` }).click();
  await page.getByRole("button", { name: `Forget: ${FULL}` }).click();
  await page.getByRole("button", { name: "Forget it" }).click();
  await expect(page.getByText(FULL)).toHaveCount(0);
});

test("the record counts the judgement that was given, and does not make a rate of it", async ({ page }) => {
  await page.goto("/setup?part=record");
  await expect(page.getByText(/^People judged 1 finished job\. .*That is too little evidence for a rate\.$/)).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});

test("every prompt can be read, with the version in use", async ({ page }) => {
  await page.goto("/setup?part=prompts");
  await expect(page.getByText("In use: the words that Dobby came with.")).toBeVisible();
  await page.getByRole("searchbox", { name: "Search prompts" }).fill("tool.cite");
  await page.getByRole("link", { name: /tool\.cite/ }).click();
  await expect(page.getByText("Its name is tool.cite.")).toBeVisible();
});
