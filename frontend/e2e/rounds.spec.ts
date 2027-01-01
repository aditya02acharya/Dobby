import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import type { JobDetail } from "../src/api/contract.ts";
import { jobRound } from "../fixtures/build.ts";
import { open, test } from "./scene.ts";

const bar = (page: Page, name: string | RegExp) => page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name });
const inPanel = async (page: Page, name: string | RegExp) => {
  if (isPhone(page)) await bar(page, name).click();
};
const brief = (page: Page) => page.getByRole("region", { name: /^What (you|was) asked for$/ });
const field = (page: Page) => page.getByRole("region", { name: /Tell Dobby|Go on with this job/ }).getByRole("textbox").first();

/** What the page sends to the server when something is done. */
async function sent(page: Page, act: () => Promise<void>): Promise<Record<string, unknown>> {
  const [request] = await Promise.all([page.waitForRequest((each) => each.method() !== "GET" && each.url().includes("/api/jobs/")), act()]);
  return (request.postDataJSON() ?? {}) as Record<string, unknown>;
}

test("an earlier round opens as it was, and one press leads back to now", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  await inPanel(page, /^Asked for/);
  await page.getByRole("button", { name: "Open round 2 as it was" }).click();
  await expect(page.getByText("Round 2", { exact: true })).toBeVisible();
  await expect(page.getByText(/This round changed 2 of 4 paragraphs/)).toBeVisible();
  await expect(page.getByRole("button", { name: /^Stop/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Go back to this" }), "not while the job works").toHaveCount(0);
  await page.goto("/jobs/job_chargers?round=1");
  await expect(page.getByText("Round 1", { exact: true })).toBeVisible();
  await expect(page.getByRole("article").getByText("Chargers", { exact: true })).toHaveCount(0);
  await inPanel(page, /^Asked for/);
  await expect(brief(page).getByText("A table lists the depots with their chargers.")).toHaveCount(0);
  await accessible(page);
  if (isPhone(page)) await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Back to now" }).click();
  await expect(page.getByRole("button", { name: "Back to now" })).toHaveCount(0);
});

test("while an earlier round is read, the job of now does not stand in its place", async ({ page }) => {
  const held = Promise.withResolvers<void>();
  await page.route("**/api/jobs/job_tickets/rounds/7", async (route) => {
    await held.promise;
    await route.continue();
  });
  await open(page, "/jobs/job_tickets?round=7");
  await expect(page.getByText("Reading round 7")).toBeVisible();
  await accessible(page);
  await expect(page.getByRole("button", { name: "Go on", exact: true })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Go on with this job" })).toHaveCount(0);
  held.resolve();
  await expect(page.getByRole("button", { name: "Back to now" })).toBeVisible();
});

test("a round that cannot be read says so alone, and leads back to now", async ({ page }) => {
  let down = true;
  await page.route("**/api/jobs/job_tickets/rounds/7", (route) =>
    down ? route.fulfill({ status: 503, json: { error: { code: "unavailable", message: "Dobby cannot read this round." } } }) : route.continue(),
  );
  await open(page, "/jobs/job_tickets?round=7");
  // The page asks a few times by itself before it says that something is wrong
  await expect(page.getByRole("alert")).toContainText("Dobby cannot read this round.", { timeout: 20_000 });
  await expect(page.getByRole("tablist", { name: "Files" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Go on with this job" })).toHaveCount(0);
  await accessible(page);
  down = false;
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Round 7", { exact: true })).toBeVisible();
  down = true;
  await page.reload();
  await page.getByRole("button", { name: "Back to now" }).click({ timeout: 20_000 });
  await expect(page).not.toHaveURL(/round=/);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("tablist", { name: "Files" })).toBeVisible();
});

test("an earlier round shows the disagreement it had", async ({ page }) => {
  await page.route("**/api/jobs/job_chargers/rounds/2", async (route) => {
    const response = await route.fetch();
    const positions = ["28 February", "Second quarter"].map((value) => ({ value, source_id: null, deliverable_id: null, note: "" }));
    const conflict = { id: "cf_then", summary: "Two dates for the connection", effect: "", claim_ids: [], source_ids: [], positions, resolved: false, resolution: "", settled_by: "" };
    await route.fulfill({ response, json: { ...(await response.json()), conflicts: [conflict] } });
  });
  await open(page, "/jobs/job_chargers?round=2");
  await inPanel(page, "What it found");
  await page.getByText("1 smaller thing, nothing to do").click();
  await page.getByText("Two dates for the connection").click();
  await expect(page.getByText("Second quarter")).toBeVisible();
});

test("a short answer that was asked for again leads to the earlier one", async ({ page }) => {
  await page.route("**/api/jobs/job_lease", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as JobDetail;
    const first = jobRound(1, "2026-12-29 14:02", { closed_at: "2026-12-29T14:03:00Z", outcome: job.outcome, spent_usd: "0.01" });
    await route.fulfill({ response, json: { ...job, round: 2, rounds: [first, jobRound(2, "09:04")] } });
  });
  await page.route("**/api/jobs/job_lease/rounds/1", async (route) => {
    const job = (await (await page.request.get("/api/jobs/job_lease")).json()) as JobDetail;
    const first = jobRound(1, "2026-12-29 14:02", { closed_at: "2026-12-29T14:03:00Z", outcome: job.outcome, spent_usd: "0.01" });
    await route.fulfill({ json: { ...first, brief: job.brief, limits: job.limits, checks: job.checks, choices: [], conflicts: [], versions: { del_answer: 1 }, sources: [1] } });
  });
  await open(page, "/jobs/job_lease");
  await page.getByRole("button", { name: "Open round 1 as it was" }).click();
  await expect(page.getByText("Round 1", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Back to now" }).click();
  await expect(page.getByRole("button", { name: "Open round 1 as it was" })).toBeVisible();
});

test("a job of forty-one rounds shows five of them, and goes on from any", async ({ page }) => {
  await open(page, "/jobs/job_tickets");
  await inPanel(page, /^Asked for/);
  const rounds = page.getByRole("region", { name: "Earlier rounds" });
  await expect(rounds.getByRole("listitem").filter({ visible: true })).toHaveCount(5);
  await rounds.getByText("35 before that").click();
  await expect(rounds.getByRole("listitem").filter({ visible: true })).toHaveCount(40);
  await rounds.getByRole("button", { name: "Open round 7 as it was" }).click();
  if (isPhone(page)) await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Go back to this" }).click();
  await expect(page.getByText("From the result of round 7.")).toBeVisible();
  const body = await sent(page, () => page.getByRole("button", { name: "Start round 42" }).click());
  expect(body).toMatchObject({ kind: "revise", from_round: 7, text: "" });
  await expect(page.getByText(/^Dobby is working on a new version\./)).toBeAttached();
});

test("a new round has terms of its own", async ({ page }) => {
  await open(page, "/jobs/job_tickets");
  await inPanel(page, "Tell Dobby");
  await field(page).fill("Say what a third zone costs.");
  await page.getByRole("checkbox", { name: /Open the cited sources again first; the oldest was read 129 days ago/ }).check();
  await expect(page.getByRole("button", { name: "Start a new job from this instead" })).toBeVisible();
  await accessible(page);
  const body = await sent(page, () => page.getByRole("button", { name: "Start round 42" }).click());
  expect(body["text"]).toBe("Open the cited sources again first. Say what a third zone costs.");
  expect(body, "what was left alone is not sent").not.toHaveProperty("limits");
});

test("a new round can do without the deadline of the last one, and says so", async ({ page }) => {
  await page.route("**/api/jobs/job_tickets", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as JobDetail;
    await route.fulfill({ response, json: { ...job, limits: { ...job.limits, deadline_at: "2026-12-31T15:00:00Z" } } });
  });
  await open(page, "/jobs/job_tickets");
  await inPanel(page, "Tell Dobby");
  await field(page).fill("Say what a third zone costs.");
  const deadline = page.getByRole("combobox", { name: "Deadline" });
  await deadline.selectOption("when it is ready");
  await expect(deadline.locator("option:checked")).toHaveText("when it is ready");
  expect(await sent(page, () => page.getByRole("button", { name: "Start round 42" }).click())).toMatchObject({ limits: { deadline_at: null } });
});

test("what was said is weighed when it takes too much room, and can be withdrawn", async ({ page }) => {
  await open(page, "/jobs/job_tickets");
  await inPanel(page, "Tell Dobby");
  const share = page.getByRole("region", { name: "What you have said" });
  await expect(share.getByText(/takes 46%/)).toBeVisible();
  expect(await sent(page, () => share.getByRole("button", { name: /^The brief covers this/ }).first().click())).toEqual({ covered: true });
  expect(await sent(page, () => share.getByRole("button", { name: /^Take it back/ }).first().click())).toEqual({ withdrawn: true });
});

test("a line that later words changed is put right in place", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  await inPanel(page, /^Asked for/);
  const line = brief(page).getByRole("listitem").filter({ hasText: "at most 2 pages" });
  await line.getByRole("button").first().click();
  await line.getByRole("button", { name: "Reword the line" }).click();
  await expect(line.getByRole("textbox")).toHaveValue("The report is in French and has at most 2 pages.");
  await page.keyboard.press("Escape");
  await line.getByRole("button", { name: "It does not concern this line" }).press("Enter");
  await expect(line.getByRole("button", { name: "It does not concern this line" })).toHaveCount(0);
});

test("after the end, a line judged with words that do not concern it is checked again", async ({ page }) => {
  await open(page, "/jobs/job_tickets");
  await inPanel(page, /^Asked for/);
  const line = brief(page).getByRole("listitem").filter({ hasText: "The student ticket" });
  await line.getByRole("button").first().click();
  await line.getByRole("button", { name: "It does not concern this line" }).click();
  await expect(line.getByRole("button", { name: "It does not concern this line" })).toHaveCount(0);
  await line.getByRole("button", { name: "Check it again" }).click();
  await expect(line.getByRole("button", { name: "Check it again" })).toHaveCount(0);
});

test("one assistant is corrected or stopped by itself", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  const assistants = page.getByRole("region", { name: "Assistants" });
  await inPanel(page, "What it found");
  await expect(assistants.getByRole("heading", { name: "Birch" })).toBeVisible();
  await accessible(page);
  await assistants.getByRole("button", { name: "Birch" }).click();
  await assistants.getByRole("button", { name: "Tell it something" }).click();
  await expect(page.getByText(/Only to Birch\./)).toBeVisible();
  await field(page).fill("Birch Town, please.");
  expect(await sent(page, () => page.getByRole("button", { name: "Send", exact: true }).click())).toMatchObject({ strand_id: "st_birch" });
  await inPanel(page, "What it found");
  await assistants.getByRole("button", { name: "Cedar" }).click();
  await assistants.getByRole("button", { name: "Stop it" }).last().click();
  await expect(assistants.getByRole("button", { name: "Cedar" })).toHaveCount(0);
});

test("an instruction that names an assistant can go to it alone", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  await inPanel(page, "Tell Dobby");
  await field(page).fill("Cedar can skip the year 2019.");
  await page.getByRole("checkbox", { name: "Only to Cedar" }).check();
  expect(await sent(page, () => page.getByRole("button", { name: "Send", exact: true }).click())).toMatchObject({ strand_id: "st_cedar" });
});

test("an instruction that was to go to one assistant does not go to another by itself", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  await inPanel(page, "Tell Dobby");
  await field(page).fill("Cedar can skip the year 2019.");
  await page.getByRole("checkbox", { name: "Only to Cedar" }).check();
  await field(page).fill("Birch can skip the year 2019.");
  await expect(page.getByRole("checkbox", { name: "Only to Birch" })).not.toBeChecked();
  expect(await sent(page, () => page.getByRole("button", { name: "Send", exact: true }).click())).toMatchObject({ strand_id: null });
});

test("stopping a later round keeps the result of the one before, unless told otherwise", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  await page.getByRole("button", { name: "Stop", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Stop, and keep what there is now" })).toBeVisible();
  expect(await sent(page, () => page.getByRole("button", { name: "Stop, and keep the result of round 2" }).click())).toMatchObject({ kind: "cancel", keep: "earlier" });
});

test("another model can take over while the job works", async ({ page }) => {
  await open(page, "/jobs/job_chargers");
  if (isPhone(page)) await bar(page, /^\$/).click();
  else await page.getByRole("button", { name: "All limits" }).click();
  await page.getByRole("combobox", { name: "Model that checks it" }).click();
  const other = page.getByRole("option").filter({ visible: true }).and(page.locator(":not([aria-selected='true']):not([aria-disabled='true'])")).first();
  expect(await sent(page, () => other.click())).toHaveProperty("review_model");
});

test("the desk says which round is at work", async ({ page }) => {
  await open(page, "/");
  await expect(page.getByRole("listitem").filter({ hasText: "Electric buses and chargers by depot" })).toContainText("Round 3.");
});

for (const theme of ["light", "dark"] as const) {
  test(`rounds can be read by everyone, ${theme}`, async ({ page }) => {
    test.slow();
    for (const path of ["job_chargers", "job_chargers?round=1", "job_tickets", "job_tickets?round=3", "job_roof"]) {
      for (const panel of isPhone(page) ? ["", "brief", "instruct", "evidence"] : [""]) {
        await open(page, `/jobs/${path}${panel && `${path.includes("?") ? "&" : "?"}panel=${panel}`}`, { theme });
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await expect(page.getByRole("status").filter({ hasText: /^Reading/ })).toHaveCount(0);
        await accessible(page);
        await fits(page);
      }
    }
  });
}

test("a round that Go on began does not give the person Dobby’s words", async ({ page }) => {
  await page.route(/\/api\/jobs\/job_chargers(\/rounds\/2)?$/, async (route) => {
    const response = await route.fetch();
    const text = "Go on from the result.\n\nStill to do, as the checks have it:\n- List the chargers.";
    const found = (await response.json()) as JobDetail & { text?: string };
    if (route.request().url().endsWith("/rounds/2")) found.text = text;
    else found.commands = found.commands.map((each) => (each.id === "cmd_chargers" ? { ...each, text, put_together: true } : each));
    await route.fulfill({ response, json: found });
  });
  await open(page, "/jobs/job_chargers?round=2");
  await inPanel(page, /^Asked for/);
  const asked = page.getByRole("region", { name: "What was asked for" }).getByText("Still to do");
  await expect(asked).toBeVisible();
  await expect(asked).not.toHaveClass(/ink/);
  await expect(page.getByText("Go on from the result.")).toHaveCount(0);
});
