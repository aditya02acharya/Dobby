import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

for (const theme of ["light", "dark"] as const) {
  test(`the timetable and its sheet are accessible and fit, ${theme}`, async ({ page }) => {
    await open(page, "/standing", { theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Three jobs run by themselves");
    await expect(page.getByText(/Nothing new\.$/)).toBeVisible();
    await expect(page.getByText("..")).toHaveCount(0);
    await accessible(page);
    await fits(page);
    await page.getByRole("link", { name: "Monday ridership note" }).click();
    await expect(page.getByRole("article", { name: "Monday ridership note" })).toBeVisible();
    await expect(page.getByText("12 runs so far")).toBeVisible();
    await accessible(page);
    await fits(page);
  });
}

test("a change is saved whole, and can be taken back before", async ({ page }) => {
  await open(page, "/standing?work=sw_ridership");
  const time = page.getByLabel("Time of day");
  await time.fill("7.15");
  await time.press("Enter");
  await page.getByRole("button", { name: "Put it back as it was" }).click();
  await expect(time).toHaveValue("06:30");
  await time.fill("7.15");
  await time.press("Enter");
  const sent = page.waitForRequest((request) => request.method() === "PUT" && request.url().endsWith("/api/standing/sw_ridership"));
  await page.getByRole("button", { name: "Save these changes" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ title: "Monday ridership note", trigger: { cron: "15 7 * * 1" }, limits: { budget_usd: "1.00" } });
  await expect(page.getByText("Saved. The next run uses it.")).toBeVisible();
});

test("work that another program starts shows its address and a command to try it", async ({ page }) => {
  await open(page, "/standing?work=sw_handover");
  await expect(page.getByText(/^http:\/\/127\.0\.0\.1:\d+\/api\/hooks\/hk_7Qm2$/)).toBeVisible();
  await expect(page.getByText(/^curl -X POST/)).toBeVisible();
  await accessible(page);
});

test("it can be run now, turned off and deleted", async ({ page }) => {
  await open(page, "/standing?work=sw_ridership");
  await page.getByRole("button", { name: "Run it now" }).click();
  await expect(page.getByRole("link", { name: "Open this run" })).toBeVisible();
  await page.getByRole("button", { name: "Turn it off" }).click();
  await expect(page.getByText(/^It is off\./)).toBeVisible();
  await page.getByRole("button", { name: "Delete it" }).click();
  await page.getByRole("button", { name: "Delete this standing work" }).click();
  await expect(page).toHaveURL(/\/standing$/);
  await expect(page.getByRole("link", { name: "Monday ridership note" })).toBeHidden();
});

test("on a phone the sheet takes the place of the list", async ({ page }) => {
  test.skip(!isPhone(page), "Both stand side by side");
  await open(page, "/standing?work=sw_ridership");
  await expect(page.getByRole("link", { name: "Electricity tariff watch" })).toBeHidden();
  await page.getByRole("link", { name: "All standing work" }).click();
  await expect(page.getByRole("link", { name: "Electricity tariff watch" })).toBeVisible();
});

test("a viewer can read it and change nothing", async ({ page }) => {
  await open(page, "/standing?work=sw_ridership", { scenario: "viewer" });
  await expect(page.getByLabel("Time of day")).toBeDisabled();
  await expect(page.getByRole("button", { name: "Run it now" })).toBeHidden();
  await expect(page.getByText("Do journeys made with a staff pass count?")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Take out/ })).toHaveCount(0);
});

test("with none yet, it says what standing work is for", async ({ page }) => {
  await open(page, "/standing", { scenario: "quiet" });
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing runs by itself yet");
  await page.getByRole("link", { name: "Write the first one" }).click();
  await expect(page.getByRole("heading", { name: "When it runs" })).toBeVisible();
});

test("an answer that holds for later runs can be taken out", async ({ page }) => {
  await open(page, "/standing?work=sw_ridership");
  const answers = page.getByRole("region", { name: "Answers that hold for every run" });
  await expect(answers.getByRole("listitem")).toHaveCount(2);
  const sent = page.waitForRequest((request) => request.method() === "DELETE");
  await answers.getByRole("button", { name: /^Take out the answer to “Which week/ }).click();
  const address = new URL((await sent).url());
  expect(address.pathname).toBe("/api/standing/sw_ridership/answers");
  expect(address.searchParams.get("question")).toMatch(/^Which week/);
  await expect(answers.getByRole("listitem")).toHaveCount(1);
  await expect(answers).toContainText("Do journeys made with a staff pass count?");
});

test("run now says whether it started or comes after the run that waits", async ({ page }) => {
  await open(page, "/standing?work=sw_ridership");
  await page.getByRole("button", { name: "Run it now" }).click();
  await expect(page.getByText("It has started.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open this run" })).toBeVisible();
  // The server names the run that was there before: that one is told to finish first.
  await page.route("**/api/standing/sw_ridership/run", async (route) => {
    const all = await page.request.get("/api/standing");
    await route.fulfill({ json: ((await all.json()) as { id: string }[]).find((each) => each.id === "sw_ridership") });
  });
  await page.getByRole("button", { name: "Run it now" }).click();
  await expect(page.getByText("It now finishes with what it has, and then the new one starts.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open this run" })).toBeHidden();
});
