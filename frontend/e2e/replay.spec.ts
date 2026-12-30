import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const REPLAY = "/jobs/job_depot/replay";

test("a job is gone through again, knowing at each point only what was known", async ({ page }) => {
  await open(page, REPLAY);
  const moment = page.getByRole("region", { name: "This moment" });
  const known = page.getByRole("region", { name: "Known by then" });
  await expect(moment.getByRole("heading")).toHaveText("The job was asked for");
  await expect(known).toContainText("Nothing had been read yet.");
  await expect(page.getByText("Nothing was written yet.")).toBeVisible();
  await accessible(page);

  await page.getByRole("button", { name: "Next" }).click();
  await page.getByRole("slider").press("End");
  await expect(known).toContainText("Connection offer FL-2291");
  await expect(known).toContainText("1 failed");
  await expect(page.getByText("$5.84 spent by then")).toBeVisible();
  await expect(page.getByRole("button", { name: "Next" })).toBeDisabled();
  await expect(page).toHaveURL(/at=\d+/);
  await accessible(page);
  await fits(page);
});

test("the list leads to a moment, with the work as it was then", async ({ page }) => {
  test.skip(isPhone(page), "On a phone the slider does this.");
  await open(page, REPLAY, { theme: "dark" });
  await page.getByRole("button", { name: /Saved version 4 of Board paper/ }).click();
  const work = page.getByRole("region", { name: "The work at this point" });
  await expect(work).toContainText("Board paper, version 4");
  await expect(work).toContainText("Charging at Ferrow Lane depot");
  await expect(work).not.toContainText("When each connection could be live");
  await accessible(page);
  await work.getByRole("link", { name: "Open this version" }).click();
  await expect(page).toHaveURL(/version=4/);
  await expect(page.getByRole("button", { name: "Newest is 6" })).toBeVisible();
});

test("single payments are there for whoever asks", async ({ page }) => {
  test.skip(isPhone(page), "The list has no room on a phone.");
  await open(page, REPLAY);
  await expect(page.getByRole("button", { name: /Paid \$/ })).toHaveCount(0);
  await page.getByRole("checkbox", { name: "Every payment, step and call" }).check();
  await expect(page.getByRole("button", { name: /Paid \$/ }).first()).toBeVisible();
});
