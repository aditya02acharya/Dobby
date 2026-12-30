import { expect, test } from "@playwright/test";
import { accessible, fits } from "./checks.ts";
import { open } from "./scene.ts";

for (const theme of ["light", "dark"] as const) {
  test(`past jobs are accessible and fit, ${theme}`, async ({ page }) => {
    await open(page, "/archive", { theme });
    await expect(page.getByRole("heading", { name: "Fuel use by route, 2023" })).toBeVisible();
    await accessible(page);
    await fits(page);
  });
}

test("a job is found by a word, and the search is kept in the address", async ({ page }) => {
  await open(page, "/archive");
  await page.getByLabel("Search past jobs").fill("lease");
  await expect(page).toHaveURL(/q=lease/);
  await expect(page.getByRole("listitem")).toHaveCount(1);
  await page.reload();
  await expect(page.getByLabel("Search past jobs")).toHaveValue("lease");
  await page.getByLabel("Search past jobs").fill("balloon");
  await expect(page.getByText("No past job mentions “balloon” here.", { exact: false })).toBeVisible();
  await page.getByRole("link", { name: "Show all" }).click();
  await expect(page.getByLabel("Search past jobs")).toHaveValue("");
  await expect(page.getByRole("heading", { name: "Fuel use by route, 2023" })).toBeVisible();
});

test("past jobs can be narrowed to how they ended", async ({ page }) => {
  await open(page, "/archive?status=blocked");
  await expect(page.getByRole("heading", { name: "Fuel use by route, 2023" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Stop closure page" })).toBeHidden();
});

test("the runs of one standing work are one row, which leads to all of them", async ({ page }) => {
  await open(page, "/archive");
  const row = page.getByRole("listitem").filter({ hasText: "Monday ridership note" });
  await expect(row).toHaveCount(1);
  await row.getByRole("link", { name: "3 runs" }).click();
  await expect(page).toHaveURL(/standing=sw_ridership/);
  await expect(row).toHaveCount(3);
});

test("only a job that did not end complete has a stamp", async ({ page }) => {
  await open(page, "/archive");
  await expect(page.getByRole("listitem").filter({ hasText: "Fuel use by route, 2023" })).toContainText("Blocked");
  await expect(page.getByRole("listitem").filter({ hasText: "Complete" })).toHaveCount(0);
});

test("work under way is not among past jobs", async ({ page }) => {
  await open(page, "/archive");
  await expect(page.getByRole("heading", { name: "Fuel use by route, 2023" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tyre suppliers compared" })).toBeHidden();
});
