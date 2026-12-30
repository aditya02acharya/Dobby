import type { Browser, BrowserContext, Page } from "@playwright/test";
import { accessible, fits } from "../e2e/checks.ts";
import { ANSWER_TITLE, BRIEFING, BRIEFING_TITLE, openPastJob, openRunningJob, signInIfAsked } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

// Every page as the real stack fills it: nothing sticks out, axe finds nothing, and with DOBBY_SHOTS
// set to a folder there are pictures to look at. Goes over a stack that the day has filled.

const SIZES = { desktop: { width: 1440, height: 900 }, phone: { width: 390, height: 844 } };
const shots = process.env["DOBBY_SHOTS"];

/** The addresses of pages that only exist once somebody has done something. */
const places: Record<string, string> = {};

let signedIn: Awaited<ReturnType<BrowserContext["storageState"]>>;

const PAGES: Record<string, () => string> = {
  desk: () => "/",
  "new-job": () => "/new",
  "new-standing": () => "/new?repeat=true",
  working: () => places["working"]!,
  approval: () => places["approval"]!,
  briefing: () => places["briefing"]!,
  "briefing-claim": () => `${places["briefing"]}?claim=1`,
  "briefing-compare": () => `${places["briefing"]}?compare=1`,
  "briefing-limits": () => `${places["briefing"]}?panel=limits`,
  answer: () => places["answer"]!,
  stopped: () => places["stopped"]!,
  replay: () => `${places["briefing"]}/replay`,
  "past-jobs": () => "/archive",
  standing: () => "/standing",
  "learning-memory": () => "/learning",
  "learning-lessons": () => "/learning?part=lessons",
  "learning-prompts": () => "/learning?part=prompts",
  "learning-record": () => "/learning?part=record",
  "setup-gateways": () => "/setup",
  "setup-models": () => "/setup?part=models",
  "setup-limits": () => "/setup?part=limits",
  "setup-people": () => "/setup?part=people",
  "setup-connections": () => "/setup?part=connections",
  "setup-system": () => "/setup?part=system",
};

const pathOf = (page: Page) => new URL(page.url()).pathname;

test.beforeAll(async ({ browser }: { browser: Browser }) => {
  const page = await browser.newPage();
  await page.goto("/");
  await signInIfAsked(page);
  // The first question of the day was answered, and the second one of that name was stopped.
  await page.goto("/archive");
  const questions = page.getByRole("link", { name: ANSWER_TITLE });
  await expect(questions).toHaveCount(2);
  places["stopped"] = (await questions.first().getAttribute("href"))!;
  places["answer"] = (await questions.last().getAttribute("href"))!;
  await openPastJob(page, BRIEFING_TITLE);
  places["briefing"] = pathOf(page);
  // A job that has stopped for two decisions, unless an earlier run has left one.
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/needs? you/);
  if ((await page.getByRole("link", { name: "Read it and decide" }).count()) === 0) {
    const answer = await page.request.post("/api/jobs", { data: { request: BRIEFING.join("\n") }, headers: { origin: new URL(page.url()).origin } });
    expect(answer.status()).toBe(201);
    await expect(page.getByRole("link", { name: "Read it and decide" })).toHaveCount(2, { timeout: 180_000 });
  }
  await openRunningJob(page, BRIEFING_TITLE);
  places["working"] = pathOf(page);
  await page.goto("/");
  await page.getByRole("link", { name: "Read it and decide" }).first().click();
  await expect(page).toHaveURL(/\/approve\//);
  places["approval"] = pathOf(page);
  signedIn = await page.context().storageState();
  await page.close();
});

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`every page holds together, ${size} and ${colorScheme}`, async ({ browser }) => {
      test.setTimeout(900_000);
      const context = await browser.newContext({ viewport, colorScheme, storageState: signedIn, reducedMotion: "reduce" });
      const page = await context.newPage();
      for (const [name, path] of Object.entries(PAGES)) {
        await test.step(name, async () => {
          await page.goto(path());
          await expect(page.getByRole("heading", { level: 1 })).toBeAttached();
          await expect(page.getByRole("status").filter({ hasText: /^Reading / })).toHaveCount(0);
          await page.evaluate(() => document.fonts.ready.then(() => undefined));
          await page.waitForTimeout(400); // the last thing asked for is drawn
          if (shots) await page.screenshot({ path: `${shots}/${name}-${size}-${colorScheme}.png` });
          await expect.soft(fits(page), `${name} fits`).resolves.toBeUndefined();
          await expect.soft(accessible(page), `${name} is accessible`).resolves.toBeUndefined();
        });
      }
      await context.close();
    });
  }
}
