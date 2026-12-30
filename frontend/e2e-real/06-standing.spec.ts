import { clockNow, line, QUESTION } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

const NAME = "Electric buses in Velmora every Monday";

test("a question is asked again every Monday, on the clock of whoever wrote it", async ({ page }) => {
  await page.goto("/standing");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing runs by itself yet");
  await page.getByRole("link", { name: "Write the first one" }).click();
  await line(page, 1).fill(QUESTION);
  await page.getByRole("combobox", { name: "How often" }).selectOption({ label: "every week" });
  await page.getByLabel("Time of day").fill("7:15");
  await page.getByLabel("Time of day").press("Enter");
  await expect(page.getByText("The next runs")).toBeVisible();
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/standing"));
  await page.getByRole("button", { name: "Set up this work" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ trigger: { kind: "cron", cron: "15 7 * * 1", timezone: expect.stringMatching(/^Asia\/(Kolkata|Calcutta)$/) } });

  // The server works out the next run in that zone, and the page shows it on this clock.
  await expect(page).toHaveURL(/\/standing\?work=/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("One job runs by itself");
  await expect(page.getByRole("table").or(page.getByRole("main"))).toContainText(/07:15/);
});

test("it is renamed, and run now without waiting for Monday", async ({ page }) => {
  await page.goto("/standing");
  await page.getByRole("main").getByRole("link", { name: QUESTION }).click();
  const work = page.getByRole("article", { name: QUESTION });
  await work.getByRole("checkbox", { name: /missed/i }).or(work.getByLabel("Time of day")).first().waitFor();
  await work.getByLabel("Time of day").fill("7:30");
  await work.getByLabel("Time of day").press("Enter");
  await work.getByRole("textbox", { name: "Name in your lists" }).fill(NAME);
  await work.getByRole("button", { name: "Save these changes" }).click();
  await expect(page.getByText("Saved. The next run uses it.")).toBeVisible();

  const renamed = page.getByRole("article", { name: NAME });
  await renamed.getByRole("button", { name: "Run it now" }).click();
  await expect(renamed.getByText("It has started.")).toBeVisible();
  await expect(renamed.getByRole("heading", { name: "1 run so far" })).toBeVisible();
  const run = renamed.getByRole("region", { name: "1 run so far" }).getByRole("listitem");
  await expect(run).toContainText("Complete", { timeout: 180_000 });
  expect(await clockNow(page, 6)).toContain(await run.getByRole("time").innerText());

  await page.getByRole("link", { name: "Open this run" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(QUESTION);
});

test("the desk lists it, and it can be turned off and deleted", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("main").getByRole("link", { name: NAME }).last().click();
  await expect(page).toHaveURL(/\/standing\?work=/);
  await page.getByRole("button", { name: "Turn it off" }).click();
  await expect(page.getByText(/^It is off\./)).toBeVisible();
  await page.getByRole("button", { name: "Delete it" }).click();
  await page.getByRole("button", { name: "Delete this standing work" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing runs by itself yet");
});
