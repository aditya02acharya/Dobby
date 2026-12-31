import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

for (const theme of ["light", "dark"] as const) {
  test(`the desk is accessible and fits, ${theme}`, async ({ page }) => {
    await open(page, "/", { theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/things need you/);
    await accessible(page);
    await fits(page);
  });
}

test("the desk leads to a decision and to a job", async ({ page }) => {
  await open(page, "/");
  await expect(page.getByRole("link", { name: "Read it and decide" })).toHaveAttribute("href", "/jobs/job_letters/approve/act_letter_2");
  await page.getByRole("link", { name: "Why the winter timetable ran late" }).click();
  await expect(page).toHaveURL(/\/jobs\/job_timetable$/);
  await expect(page.getByRole("main")).toBeFocused();
});

test("the browser's tab counts what is waiting", async ({ page }) => {
  await open(page, "/");
  await expect(page).toHaveTitle("(4) Desk, Dobby");
});

test("every place can be reached from the top line", async ({ page }) => {
  await open(page, "/");
  for (const [name, path] of [["Past jobs", "/archive"], ["Standing work", "/standing"], ["Setup", "/setup"]] as const) {
    if (isPhone(page)) await page.getByRole("button", { name: "Menu" }).click();
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
});

test("a chosen theme stays after reloading", async ({ page }) => {
  await open(page, "/");
  await page.getByRole("button", { name: isPhone(page) ? "Menu" : "Mara Lindqvist" }).click();
  await page.getByRole("radio", { name: "Dark" }).check();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await accessible(page);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("N starts a new job", async ({ page }) => {
  await open(page, "/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("n");
  await expect(page.getByLabel("Line 1 of the brief")).toBeFocused();
  await page.goto("/archive");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.keyboard.press("n");
  await expect(page).toHaveURL(/\/new$/);
});

test("nobody signed in is asked to sign in, and goes on to where they were going", async ({ page }) => {
  await open(page, "/setup?part=models", { scenario: "signed-out" });
  await expect(page).toHaveURL(/\/sign-in\?next=/);
  await accessible(page);
  await page.getByLabel("Name").fill("Mara Lindqvist");
  await page.getByLabel("Passcode").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("This name and passcode do not match.");
  await page.getByLabel("Passcode").fill("let me in");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/setup\?part=models$/);
});

test("New job is offered wherever the blank sheet is not in view already", async ({ page }) => {
  const link = page.getByRole("banner").getByRole("link", { name: "New job" });
  await open(page, "/archive");
  await link.click();
  await expect(page).toHaveURL(/\/new$/);
  await expect(page.getByLabel("Line 1 of the brief")).toBeVisible();
  await expect(link).toHaveCount(0);
  await open(page, "/");
  await expect(page.getByRole("form", { name: "New job" })).toBeVisible();
  await expect(link).toHaveCount(0);
});

test("the first run leads to setting up", async ({ page }) => {
  await open(page, "/", { scenario: "first-run" });
  await expect(page).toHaveURL(/\/start$/);
  await expect(page.getByRole("banner").getByRole("link", { name: "New job" })).toHaveCount(0);
  if (isPhone(page)) await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: /^(Desk|Past jobs|Standing work|Setup)$/ })).toHaveText(["Setup"]);
});

test("on a phone the band of the demonstration does not cover the stamp of a job", async ({ page }) => {
  test.skip(!isPhone(page), "Beside each other on a wide window.");
  await page.route("**/api/desk", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), demo: true } });
  });
  await open(page, "/jobs/job_lesson");
  const band = page.getByText("The answers come from a script, not from a model.");
  await expect(band).toBeVisible();
  await expect(page.getByRole("button", { name: "Open the page" })).toBeVisible();
  await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
  await expect(band).not.toBeInViewport();
});

test("the face of the results is there before the first of them", async ({ page }) => {
  const asked = page.waitForRequest(/faustina-latin-wght-normal.*\.woff2/);
  await open(page, "/setup");
  await asked;
});

test("a demonstration says that it is one", async ({ page }) => {
  await open(page, "/", { scenario: "demo" });
  await expect(page.getByText("The answers come from a script, not from a model.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
});

test("says when the connection is lost", async ({ page }) => {
  await open(page, "/", { scenario: "offline" });
  await expect(page.getByText("Connection lost.")).toBeVisible({ timeout: 10_000 });
  await accessible(page);
});

test("a change made in another tab shows up here", async ({ page, context }) => {
  await open(page, "/");
  await expect(page.getByRole("heading", { level: 3, name: /Voltaro/ })).toBeVisible();
  const fingerprint = await page.evaluate(async () => {
    const job = (await (await fetch("/api/jobs/job_letters")).json()) as { actions: { id: string; fingerprint: string }[] };
    return job.actions.at(-1)!.fingerprint;
  });
  const other = await context.newPage();
  await other.goto("/archive");
  await other.evaluate(
    (print) =>
      fetch("/api/jobs/job_letters/actions/act_letter_2/decision", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ approve: false, fingerprint: print }),
      }),
    fingerprint,
  );
  await expect(page.getByRole("heading", { level: 3, name: /Voltaro/ })).toBeHidden();
});

test("an address that does not exist says so", async ({ page }) => {
  await open(page, "/nowhere");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("There is nothing at this address");
  await expect(page.getByRole("banner").getByRole("link", { name: "Dobby" })).toBeVisible();
});

test("a job that is gone says so, and leads somewhere", async ({ page }) => {
  await open(page, "/jobs/none");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("There is nothing at this address");
  await expect(page.getByRole("link", { name: "look through past jobs" })).toBeVisible();
});
