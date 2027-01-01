import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import type { Desk, JobDetail } from "../src/api/contract.ts";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

for (const theme of ["light", "dark"] as const) {
  test(`every kind of decision is accessible and fits, ${theme}`, async ({ page }) => {
    await open(page, "/", { scenario: "decisions", theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Nine things need you/);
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
  await expect(page.getByRole("main")).toContainText("Dobby assumed this");
  await page.getByRole("button", { name: /^9 hours, 21:30 to 06:30/ }).click();
  await expect(page.getByText("You answered: 9 hours, 21:30 to 06:30")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Three things need you/);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/^Three things need you/);
  await expect(page.getByText("You answered: 9 hours, 21:30 to 06:30")).toBeHidden();
});

test("an email that may have been lost is asked about in plain words, with what it was under them", async ({ page }) => {
  await open(page, "/");
  const lost = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: "Did this email arrive?" }) });
  await expect(lost, "who cannot find out may leave it").toContainText("If nobody knows, leave it open. Dobby does not do it again by itself.");
  await expect(lost).toContainText("Email “Fire door inspection summary” to repairs@kestrel.example. The mail server dropped the connection");
  await lost.getByRole("button", { name: /^It did not/ }).click();
  await expect(page.getByText("You said that it did not happen.")).toBeVisible();
});

test("work that Dobby paused is turned on again where it is asked", async ({ page }) => {
  await open(page, "/", { scenario: "decisions" });
  const saved = page.waitForRequest((request) => request.method() === "PUT" && request.url().includes("/api/standing/"));
  await page.getByRole("button", { name: "Turn it on" }).click();
  expect((await saved).postDataJSON()).toMatchObject({ active: true });
  await expect(page.getByText("It is on again.")).toBeVisible();
});

test("a question can be answered in one's own words", async ({ page }) => {
  await open(page, "/");
  await page.getByRole("button", { name: "Another answer" }).first().click();
  await expect(page.getByLabel("Your answer")).toBeFocused();
  await page.getByLabel("Your answer").fill("Seven hours from November to March");
  await page.getByRole("button", { name: "Send this answer" }).click();
  await expect(page.getByText("You answered: Seven hours from November to March")).toBeVisible();
});

test("ending the job is not offered as an answer to its question", async ({ page }) => {
  await page.route("**/api/desk", async (route) => {
    const response = await route.fetch();
    const desk = (await response.json()) as Desk;
    const item = desk.attention.find(({ question }) => question)!;
    await route.fulfill({ response, json: { ...desk, attention: [{ ...item, question: { ...item.question!, assumption: "", options: ["Yes", "No"] } }] } });
  });
  await open(page, "/");
  const answers = page.getByRole("list").filter({ has: page.getByRole("button", { name: "Yes", exact: true }) }).last();
  await expect(answers.getByRole("button")).toHaveText(["Yes", "No"]);
  await page.getByRole("button", { name: "Finish and leave this open" }).click();
  await expect(page.getByText("It finishes with what it has, and says what is missing.")).toBeVisible();
});

test("a job that ended says its question with the reason, or how many there are, and what is missing", async ({ page }) => {
  await open(page, "/", { scenario: "ended" });
  const about = (title: string) => page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: title }) });
  await expect(about("Which opening date goes to the council?")).toContainText("The later date is newer, but only a newspaper reports it.");
  await expect(about("3 things need you.")).toHaveCount(1);
  await expect(page.getByRole("region", { name: "Finished" })).toContainText("“Alle Ausnahmen stehen darin.” is not met: Die Erlaubnis des Vorstands");
  await fits(page);
});

test("a job at its limit gets the amount that was written", async ({ page }) => {
  await open(page, "/");
  const raise = page.waitForRequest((request) => request.method() === "PATCH");
  const blank = page.getByLabel(/could spend|New limit|limit in dollars/i).first();
  await blank.fill("15");
  await blank.press("Enter");
  await page.getByRole("button", { name: /^Go on, for \$7\.00 more/ }).click();
  expect((await raise).postDataJSON()).toMatchObject({ budget_usd: "15" });
  await expect(page.getByRole("button", { name: /^Go on, for/ })).toBeHidden();
});

test("an uncertain delivery has two answers of equal weight", async ({ page }) => {
  await open(page, "/");
  const [yes, no] = [page.getByRole("button", { name: /^It did(?! not)/ }), page.getByRole("button", { name: /^It did not/ })];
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
  const [need, sheet, running] = [await top("Email “Ferrow Lane charger tender: two questions” to bids@voltaro.example?"), await top("New job"), await top("Under way")];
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

test("when Dobby has stopped, that is said first and no job claims to be at work", async ({ page }) => {
  await open(page, "/", { scenario: "broken" });
  await expect(page.getByText("Dobby stopped working at 10:26.")).toBeVisible();
  const said = (await page.getByText("Dobby stopped working at 10:26.").boundingBox())!;
  expect(said.y).toBeLessThan((await page.getByRole("heading", { level: 1 }).boundingBox())!.y);
  const rows = page.getByRole("region", { name: "Under way" }).getByRole("listitem");
  await expect(rows.filter({ hasText: "Stands still since 10:26." })).toHaveCount((await rows.count()) - 1);
  await expect(rows.filter({ hasText: "Tyre suppliers compared" })).toContainText("Paused by Mara Lindqvist.");
  await expect(rows.filter({ hasText: /Writing|Checking|Trying|reading/ })).toHaveCount(0);
  await accessible(page);
  await fits(page);
  await page.getByRole("link", { name: "See what is wrong" }).click();
  await expect(page.getByRole("heading", { name: "Two parts have stopped: the worker and the sandbox." })).toBeVisible();
});

test("a job that ended complete has no stamp, and the day of each stands beside it", async ({ page }) => {
  await open(page, "/");
  const rows = page.getByRole("region", { name: "Finished" }).getByRole("listitem");
  await expect(rows.filter({ hasText: "Why the winter timetable ran late" })).toContainText("Partial");
  await expect(rows.filter({ hasText: "Fuel use by route" })).toContainText("yesterday");
  await expect(rows.filter({ hasText: "Complete" })).toHaveCount(0);
});

/** The desk as it is read while the page stays open. */
async function changing(page: Page, change: (desk: Record<string, unknown>) => void) {
  await page.route("**/api/desk", async (route) => {
    const response = await route.fetch();
    const desk = (await response.json()) as Record<string, unknown>;
    change(desk);
    await route.fulfill({ response, json: desk });
  });
}

/** The desk is read again every half minute. */
const readAgain = async (page: Page) => {
  await Promise.all([page.waitForResponse("**/api/desk"), page.clock.runFor(31_000)]);
};

test("a decision that arrives does not take the sheet from somebody who writes on it", async ({ page }) => {
  let arrived = false;
  await page.clock.install({ time: "2026-12-30T10:40:00Z" });
  await changing(page, (desk) => {
    if (!arrived) desk["attention"] = [];
  });
  await page.goto("/__scenario/usual?clock=fixed&to=/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
  const line = page.getByLabel("Line 1 of the brief");
  await line.click();
  await page.keyboard.type("Compare two ");
  arrived = true;
  await readAgain(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Four things need you.");
  await page.keyboard.type("options");
  await expect(line).toHaveValue("Compare two options");
});

test("what is new stays new while the desk is open", async ({ page }) => {
  await page.clock.install({ time: "2026-12-30T10:40:00Z" });
  await page.goto("/__scenario/usual?clock=fixed&to=/");
  const news = page.getByRole("region", { name: "Finished" }).getByRole("link", { name: /^New: / });
  await expect(news).toHaveCount(2);
  await Promise.all([page.waitForResponse("**/api/desk/seen*"), page.clock.runFor(3_000)]);
  await readAgain(page);
  // The page shows what it was told only after the next frame.
  await page.clock.runFor(1_000);
  await expect(news).toHaveCount(2);
});

test("a job does not claim to be at work while Dobby has stopped", async ({ page }) => {
  await open(page, "/jobs/job_depot", { scenario: "broken" });
  await expect(page.getByText("Stands still since 10:26.")).toBeVisible();
  await expect(page.getByText(/Writing section 4/)).toHaveCount(0);
  await open(page, "/jobs/job_stocktake", { scenario: "broken" });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText(/Stands still/)).toHaveCount(0);
});

test("turning a tablet leaves the sheet and the caret where they are", async ({ page }) => {
  for (const calm of [false, true]) {
    if (calm) {
      await page.route("**/api/desk", async (route) => {
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...(await response.json()), attention: [] } });
      });
    }
    await page.setViewportSize({ width: 1180, height: 820 });
    await open(page, "/");
    const field = page.getByLabel("Line 1 of the brief");
    await field.fill("Compare the depots");
    await field.evaluate((area: HTMLTextAreaElement) => {
      area.setSelectionRange(7, 7);
      Object.assign(globalThis, { field: area });
    });
    for (const width of [820, 1180]) {
      await page.setViewportSize({ width, height: 2000 - width });
      await expect(page.locator("[data-columns]")).toHaveCount(width > 960 ? 1 : 0);
      await expect(field).toBeFocused();
      expect(await field.evaluate((area: HTMLTextAreaElement) => [area === (globalThis as { field?: unknown }).field, area.selectionStart])).toEqual([true, 7]);
      await fits(page);
    }
  }
});

for (const kind of ["outage", "model"]) {
  test(`while the work is checked, another model takes over the checks and not the work, ${kind}`, async ({ page }) => {
    await page.route("**/api/desk", async (route) => {
      const desk = (await (await route.fetch()).json()) as Desk;
      const text = "The model that checks the work has not answered.";
      desk.attention = desk.attention.filter((item) => item.kind === "model").map((item) => ({ ...item, kind, text }));
      await route.fulfill({ json: desk });
    });
    await page.route("**/api/jobs/job_poster", async (route) => {
      const job = (await (await route.fetch()).json()) as JobDetail;
      await route.fulfill({ json: { ...job, phase: "check" } });
    });
    await open(page, "/", { scenario: "decisions" });
    await expect(page.getByRole("heading", { name: /^The model that checks the work/ })).toBeVisible();
    const change = page.waitForRequest((request) => request.method() === "PATCH" && request.url().endsWith("/model"));
    await page.getByRole("button", { name: /^Try .+ again/ }).click();
    const { model, review_model: reviewer } = (await change).postDataJSON() as { model?: string; review_model?: string };
    expect(model).toBeUndefined();
    expect(reviewer).toBeTruthy();
  });
}

test("what is down and no model leads to where it says what is wrong", async ({ page }) => {
  await page.route("**/api/desk", async (route) => {
    const desk = (await (await route.fetch()).json()) as Desk;
    const text = "The sandbox has not answered since 10:02. Dobby goes on trying.";
    desk.attention = desk.attention.filter((item) => item.kind === "model").map((item) => ({ ...item, kind: "away", text }));
    await route.fulfill({ json: desk });
  });
  await open(page, "/", { scenario: "decisions" });
  await expect(page.getByRole("heading", { name: /^The sandbox has not answered/ })).toBeVisible();
  await page.getByRole("link", { name: "See what is wrong" }).click();
  await expect(page).toHaveURL(/setup\?part=system/);
});

test("an email waits without an opinion that comes in late, and two jobs of one name are told apart in a line", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => request.url().includes("/api/jobs/") && asked.push(new URL(request.url()).pathname));
  await page.route("**/api/desk", async (route) => {
    const desk = (await (await route.fetch()).json()) as Desk;
    desk.attention = desk.attention.filter(({ kind }) => kind === "approval");
    const same = desk.running.find(({ id }) => id === desk.attention[0]!.job_id)!;
    desk.running.push({ ...same, id: "job_twin" });
    await route.fulfill({ json: desk });
  });
  await open(page, "/");
  await expect(page.getByRole("link", { name: "Read it and decide" })).toBeVisible();
  await expect(page.getByText("After your yes")).toHaveCount(0);
  expect(asked, "nothing more to read, so nothing moves").toEqual([]);
  const about = page.getByText(/, asked for /);
  // As separate columns each part has lines of its own, and the comma begins one.
  expect(await about.evaluate((line) => getComputedStyle(line).display)).toBe("block");
});

for (const path of ["/", "/archive", "/jobs/job_tunnel/replay"]) {
  test(`a word without an end does not widen the page, ${path}`, async ({ page }) => {
    const endless = `See https://example.com/${"reports-of-the-year-".repeat(20).replaceAll("-", "")} for it.`;
    await page.route(/\/api\/(desk|jobs)(\?|$|\/job_tunnel(\/trace.*)?$)/, async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, body: (await response.text()).replace(/"headline":"(?:[^"\\]|\\.)*"/g, () => `"headline":${JSON.stringify(endless)}`) });
    });
    await open(page, path, { scenario: "ended" });
    await expect(page.getByText(endless).first()).toBeVisible();
    await fits(page);
  });
}
