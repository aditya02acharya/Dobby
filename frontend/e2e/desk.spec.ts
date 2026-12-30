import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

for (const theme of ["light", "dark"] as const) {
  test(`every kind of decision is accessible and fits, ${theme}`, async ({ page }) => {
    await open(page, "/", { scenario: "decisions", theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Ten things need you/);
    await accessible(page);
    await fits(page);
  });

  test(`the demonstration band is accessible, ${theme}`, async ({ page }) => {
    await open(page, "/", { scenario: "demo", theme });
    await expect(page.getByText("Demonstration.", { exact: true })).toBeVisible();
    await accessible(page);
    await fits(page);
  });
}

test("a question is answered on the desk, and its answer stays there", async ({ page }) => {
  await open(page, "/");
  await page.getByRole("button", { name: "Yes, 9 hours" }).click();
  await expect(page.getByText("You answered: Yes, 9 hours")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Three things need you/);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Three things need you/);
  await expect(page.getByText("You answered: Yes, 9 hours")).toBeHidden();
});

test("a question can be answered in one's own words", async ({ page }) => {
  await open(page, "/");
  await page.getByRole("button", { name: "Answer in your own words" }).click();
  await expect(page.getByLabel("Your answer")).toBeFocused();
  await page.getByLabel("Your answer").fill("Seven hours from November to March");
  await page.getByRole("button", { name: "Send this answer" }).click();
  await expect(page.getByText("You answered: Seven hours from November to March")).toBeVisible();
});

test("a job at its limit gets the amount that was written", async ({ page }) => {
  await open(page, "/");
  const raise = page.waitForRequest((request) => request.method() === "PATCH");
  const blank = page.getByLabel(/could spend|New limit|limit in dollars/i).first();
  await blank.fill("15");
  await blank.press("Enter");
  await page.getByRole("button", { name: "Raise its limit to $15.00" }).click();
  expect((await raise).postDataJSON()).toMatchObject({ budget_usd: "15" });
  await expect(page.getByRole("button", { name: /^Raise its limit/ })).toBeHidden();
});

test("an uncertain delivery has two answers of equal weight", async ({ page }) => {
  await open(page, "/");
  const [yes, no] = [page.getByRole("button", { name: "It happened" }), page.getByRole("button", { name: "It did not happen" })];
  const looks = (button: typeof yes) => button.evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(await looks(yes)).toBe(await looks(no));
  await yes.click();
  await expect(yes).toBeHidden();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Three things need you/);
});

test("what ended since the last visit is new until the desk has been looked at", async ({ page }) => {
  const sent = page.waitForRequest((request) => new URL(request.url()).pathname === "/api/desk/seen");
  await open(page, "/");
  await expect(page.getByRole("region", { name: "Finished" }).getByRole("link", { name: /^New: / })).not.toHaveCount(0);
  // The moment at which the desk was read, so that what ends later stays new.
  expect(new URL((await sent).url()).searchParams.get("at")).toBe("2026-12-30T10:40:00Z");
  await page.reload();
  await expect(page.getByRole("region", { name: "Finished" }).getByRole("link", { name: /^New: / })).toHaveCount(0);
});

test("on a phone, decisions come before the blank sheet", async ({ page }) => {
  test.skip(!isPhone(page), "The columns stand side by side");
  await open(page, "/");
  const top = async (name: string) => (await page.getByRole("heading", { name }).boundingBox())!.y;
  const [need, sheet, running] = [await top("Send the clarification letter to Voltaro Charging?"), await top("New job"), await top("Under way")];
  expect(need).toBeLessThan(sheet);
  expect(sheet).toBeLessThan(running);
});

test("a viewer sees the work and is asked for nothing", async ({ page }) => {
  await open(page, "/", { scenario: "viewer" });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Nothing needs you/);
  await expect(page.getByRole("form", { name: "New job" })).toBeHidden();
  await expect(page.getByRole("banner").getByRole("link", { name: "New job" })).toBeHidden();
  await accessible(page);
});
