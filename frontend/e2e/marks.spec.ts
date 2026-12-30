import { expect, test } from "@playwright/test";
import { SPECIMEN } from "../playwright.config.ts";
import { accessible, fits, isPhone } from "./checks.ts";

for (const theme of ["light", "dark"] as const) {
  test(`every mark is accessible and fits, ${theme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.goto(SPECIMEN);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Specimen");
    await accessible(page);
    await fits(page);
  });
}

test("a claim is opened by its number and by its words", async ({ page }) => {
  await page.goto(SPECIMEN);
  const words = page.locator('[data-claim~="6"][data-standing]').first();
  await words.click();
  await expect(words).toHaveAttribute("data-current", /.*/);
  await page.getByRole("button", { name: /^Claim 5\./ }).first().click();
  await expect(words).not.toHaveAttribute("data-current", /.*/);
});

test("a dialog keeps the keyboard inside, and gives it back", async ({ page }) => {
  await page.goto(SPECIMEN);
  const opener = page.getByRole("button", { name: "Delete this job" });
  await opener.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Delete this job?" });
  await expect(dialog).toBeVisible();
  for (let press = 0; press < 5; press += 1) await page.keyboard.press("Tab");
  await expect(dialog.locator(":focus")).toHaveCount(1);
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(opener).toBeFocused();
});

test("a stamp opens its checks", async ({ page }) => {
  await page.goto(SPECIMEN);
  await page.getByRole("button", { name: "Not finished: 1 failed, 5 to run" }).click();
  await expect(page.getByRole("dialog", { name: "Not finished" })).toContainText("1 failed, 6 passed");
  await accessible(page);
});

test("on a phone a margin opens from the bar and Escape closes it", async ({ page }) => {
  test.skip(!isPhone(page), "On a wide screen the margin is always there");
  await page.goto(SPECIMEN);
  const margin = page.getByRole("region", { name: "A margin" });
  await expect(margin).toBeHidden();
  await page.getByRole("button", { name: /^Margin/ }).click();
  await expect(margin).toBeFocused();
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(margin).toBeHidden();
  await expect(page.getByRole("button", { name: /^Margin/ })).toBeFocused();
});
