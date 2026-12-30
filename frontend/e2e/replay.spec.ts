import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const WENT = "/jobs/job_depot/replay";

for (const theme of ["light", "dark"] as const) {
  test(`what a job turned on is told in order, and why, ${theme}`, async ({ page }) => {
    await open(page, WENT, { theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("How it went");
    const moments = page.getByRole("list", { name: "What happened" });
    await expect(moments.getByRole("listitem").first()).toContainText("Mara Lindqvist asked for this.");
    expect(await moments.getByRole("listitem").count()).toBeLessThan(13);
    await accessible(page);

    await moments.getByRole("button", { name: /A check failed: Changing the price/ }).click();
    await expect(page).toHaveURL(/at=\d+/);
    const why = page.getByRole("region", { name: "Why it is so" });
    await expect(why.getByRole("term")).toHaveText(["By", "Rests on", "Checked", "If wrong"]);
    await accessible(page);
    await fits(page);
  });
}

test("a saved version leads to the work as it was", async ({ page }) => {
  await open(page, WENT);
  await page.getByRole("button", { name: /saved version 4 of “Board paper”/ }).click();
  await page.getByRole("link", { name: "Open this version" }).click();
  await expect(page).toHaveURL(/version=4/);
  await expect(page.getByRole("tabpanel")).not.toContainText("When each connection could be live");
  await page.getByRole("button", { name: "Show the newest, version 6" }).click();
  await expect(page.getByRole("tabpanel")).toContainText("When each connection could be live");
});

test("everything else is there for whoever asks", async ({ page }) => {
  await open(page, WENT);
  await expect(page.getByRole("button", { name: /Dobby paid \$/ })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Everything it read, wrote down, checked and paid" }).check();
  await expect(page.getByRole("button", { name: /Dobby paid \$/ }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: /Dobby read “Vehicle delivery schedule”/ })).toBeVisible();
});

test("a guess is written as one", async ({ page }) => {
  test.skip(isPhone(page), "The colour is the same on a phone.");
  await open(page, "/jobs/job_shelters/replay");
  await expect(page.getByText("Dobby assumed: A shelter lasts twenty years.")).toHaveClass(/pencil/);
});
