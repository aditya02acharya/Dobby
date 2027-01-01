import type { Locator, Page } from "@playwright/test";
import { expect } from "@playwright/test";
import type { Attention, JobDetail } from "../src/api/contract.ts";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

// Where a job stands before its end: at one glance what is done, going on, still to come and wrong,
// and whether anybody is needed. The jobs are records of real ones, and what was made from them.

const RECORDED = ["longresearch", "coderepair", "letterwaits", "oneline", "stuck", "fourteenlines", "laterround", "justcorrected", "ujustgiven", "uaskswhileitworks", "usecondrepair", "upicture", "upaused", "umodelaway"];
const MADE = ["newworkbook", "newslides", "newpage", "newpicture", "newcode", "pictureagain", "moneyout", "timeout", "dayout", "modelgone", "modelaway", "sandboxaway", "sandboxblink", "faults"];
/** On a phone the work of a job begins above 680px. Beside each that needs more stands why. */
const HIGHEST: Record<string, number> = { moneyout: 740 }; // a name of two parts, what is wrong, the price of going on and a line that is not met

const show = (page: Page, job: string, more = "", theme: "light" | "dark" = "light"): Promise<void> => open(page, `/jobs/job_${job}${more}`, { scenario: "standing", theme });
const asked = (page: Page): Locator => page.getByRole("region", { name: /^What (you|was) asked for$/ });
/** What needs somebody, above the work. */
const block = (page: Page): Locator => page.locator("[data-here]");
const head = (page: Page): Locator => page.locator("header").filter({ has: page.getByRole("heading", { level: 1 }) });
const work = (page: Page): Locator => page.getByRole("tabpanel");
const list = async (page: Page): Promise<void> => {
  if (isPhone(page)) await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: /^Asked for/ }).click();
};
const top = (which: Locator): Promise<number> => which.evaluate((each) => each.getBoundingClientRect().top + scrollY);
const left = (which: Locator): Promise<number> => which.evaluate((each) => each.getBoundingClientRect().left);

for (const job of [...RECORDED, ...MADE]) {
  test(`${job}: is clear, says a thing once and keeps the work high`, async ({ page }) => {
    await show(page, job);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(work(page).or(page.getByText("The work", { exact: true })).first()).toBeVisible();
    await fits(page);
    await accessible(page);
    // At most one thing is asked at a time, and one button is the next step.
    expect(await block(page).count()).toBeLessThanOrEqual(1);
    if (isPhone(page) && (await page.locator("[data-from]").count()) > 0) expect(await top(page.locator("[data-from]").first())).toBeLessThanOrEqual(HIGHEST[job] ?? 680);
    const said = await page.evaluate(() =>
      [...document.querySelectorAll("header h1, header p, [data-here] :is(h3, p), [role=tabpanel] :is(h3, li > p, li > button)")]
        .filter((each) => each.checkVisibility())
        .map((each) => each.textContent.trim())
        .filter((words) => words.length > 12),
    );
    expect(said.filter((words, at) => said.indexOf(words) !== at)).toEqual([]);
  });
}

test("is as clear in the dark, and where there is little room", async ({ page }) => {
  for (const job of ["longresearch", "fourteenlines", "letterwaits", "umodelaway", "moneyout"]) {
    await show(page, job, "", "dark");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await accessible(page);
  }
  if (isPhone(page)) return;
  await page.setViewportSize({ width: 1100, height: 800 });
  for (const job of ["longresearch", "fourteenlines", "usecondrepair"]) {
    await show(page, job);
    await expect(work(page)).toBeVisible();
    await fits(page);
  }
});

test("each failure that is counted has one red mark in the list, and no more", async ({ page }) => {
  await show(page, "fourteenlines");
  await list(page);
  const sum = asked(page).getByRole("list", { name: "How the lines stand" });
  await expect(sum.getByRole("listitem")).toHaveText(["1 not met", "4 being checked", "6 met", "3 not checked yet"]);
  const lines = asked(page).getByRole("list", { name: "Lines", exact: true }).getByRole("listitem");
  await expect(lines).toHaveCount(14);
  await expect(lines.locator("[data-state=wrong]")).toHaveCount(1);
  await expect(lines.locator("[data-state=now]")).toHaveCount(4);
  await expect(lines.locator("[data-state=met]")).toHaveCount(6);
  await expect(lines.locator("[data-state=written]")).toHaveCount(3);
  await expect(lines.filter({ has: page.locator("[data-state=wrong]") })).toContainText("It does not say until when days can be taken in the next year.");
  // It is the first to be seen, and the others keep their order.
  await expect(lines.first().locator("[data-state=wrong]")).toHaveCount(1);
  expect(await lines.locator("[data-pick] > span:nth-of-type(2)").allInnerTexts()).toEqual(["5", "1", "2", "3", "4", "6", "7", "8", "9", "10", "11", "12", "13", "14"]);
  // The sum explains the marks, so it stays where the list moves under it.
  await lines.last().scrollIntoViewIfNeeded();
  await expect(sum).toBeInViewport();
});

test("the lines are reached with the keyboard, and one opened says all of it", async ({ page }) => {
  await show(page, "fourteenlines", isPhone(page) ? "?panel=brief" : "");
  const lines = asked(page).getByRole("list", { name: "Lines", exact: true });
  await lines.getByRole("button").first().focus();
  for (let count = 0; count < 4; count += 1) await page.keyboard.press("ArrowDown");
  await expect(page).toHaveURL(/clause=/);
  await expect(lines.getByRole("listitem").nth(4).getByRole("button").first()).toBeFocused();
  await expect(lines.getByRole("listitem").nth(4).getByRole("button", { name: "Correct it" })).toBeVisible();
  await accessible(page);
  if (!isPhone(page)) return;
  await show(page, "ujustgiven", "?panel=brief");
  await expect(asked(page).getByText("map.pdf")).toBeVisible();
  await accessible(page);
});

test("beside a red mark it says who puts it right, and the word at the right opens nothing", async ({ page }) => {
  await show(page, "coderepair");
  await expect(head(page)).toContainText("Dobby is working on what is not met. Nothing for you to do.");
  await show(page, "letterwaits");
  await expect(page.getByText("Waiting", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Waiting", exact: true })).toHaveCount(0);
  await expect(head(page)).toContainText("Two things need you. Nothing goes on until you answer.");
});

test("two things come one after the other, and an answer leads to the next", async ({ page }) => {
  await show(page, "letterwaits");
  const first = await block(page).getByRole("heading").innerText();
  await expect(block(page)).toContainText("1 of 2");
  // What comes after is named, because the list of lines need not have it.
  const next = block(page).getByRole("button", { name: /^Or first: / });
  const second = (await next.innerText()).replace("Or first: ", "");
  expect(second).not.toBe(first);
  await next.click();
  await expect(block(page)).toContainText("2 of 2");
  await expect(block(page).getByRole("heading")).toHaveText(second);
  await expect(block(page)).toContainText(/After your yes it is sent as it stands, before any check|The lease names/);
  if (await block(page).getByRole("link", { name: "Say yes or no" }).isVisible()) await block(page).getByRole("button", { name: /^Or first: / }).click();
  const sent = page.waitForRequest((request) => request.url().endsWith("/answer"));
  await block(page).getByRole("button", { name: /^That is right/ }).click();
  expect((await sent).postDataJSON()).toMatchObject({ answer: "Goes to J. Okafor, who signed the lease for Holmbridge" });
  await expect(block(page).getByRole("heading")).toHaveText(/^Email “End of the lease/);
  await expect(block(page)).not.toContainText("of 2");
});

/** The job as the server would send it at another moment. What `change` does can differ from one reading to the next. */
const changed = (page: Page, job: string, change: (detail: JobDetail) => void) =>
  page.route(new RegExp(`/api/jobs/job_${job}$`), async (route) => {
    const response = await route.fetch();
    const detail = (await response.json()) as JobDetail;
    change(detail);
    await route.fulfill({ response, json: detail });
  });

test("what somebody is answering stays under their hands when another thing comes or goes", async ({ page }) => {
  let shown = [1];
  let all: Attention[] = [];
  await page.route(/\/api\/desk$/, async (route) => {
    const response = await route.fetch();
    const desk = (await response.json()) as { attention: Attention[] };
    all = desk.attention.filter(({ job_id: id }) => id === "job_letterwaits").toSorted((one) => (one.kind === "question" ? 1 : -1));
    await route.fulfill({ response, json: { ...desk, attention: shown.map((at) => all[at]) } });
  });
  await show(page, "letterwaits");
  await block(page).getByRole("button", { name: "Another answer" }).click();
  await block(page).getByRole("textbox").fill("To the agent, not");
  shown = [0, 1];
  const read = page.waitForResponse(/\/api\/desk$/);
  await page.evaluate(() => new BroadcastChannel("dobby-events").postMessage({ kind: "event", event: { seq: 9e6, job_id: "job_letterwaits", type: "action.proposed", actor: "person", at: "2026-12-30T10:40:00Z", data: {} } }));
  await read;
  await expect(block(page)).toContainText("2 of 2");
  await expect(block(page).getByRole("textbox")).toHaveValue("To the agent, not");
});

test("a job that only sends something shows it while it waits for a yes, and not only at the end", async ({ page }) => {
  await changed(page, "letterwaits", (job) => (job.deliverables = []));
  await show(page, "letterwaits");
  await expect(page.getByText("Subject", { exact: true })).toBeVisible();
  // It goes out before it is checked, and why Dobby wants to send it is told where it is decided.
  if (await block(page).getByRole("heading", { name: /^Who/ }).isVisible()) await block(page).getByRole("button", { name: /^Or first: / }).click();
  await expect(block(page)).toContainText("After your yes it is sent as it stands, before any check.");
  await expect(block(page)).not.toContainText("You asked for it to be sent");
  await fits(page);

  await block(page).getByRole("link", { name: "Say yes or no" }).click();
  await expect(page.getByRole("region", { name: "What would leave" })).toBeVisible();
  if (isPhone(page)) await page.getByRole("navigation", { name: "Parts of this decision" }).getByRole("button", { name: /Decide/ }).click();
  await expect(page.getByText("exactly as shown. After your yes it is sent as it stands, before any check.")).toBeVisible();
  await fits(page);
});

test("only an assistant that is at work has the mark of it", async ({ page }) => {
  await changed(page, "longresearch", (job) => {
    for (const strand of job.strands) {
      if (strand.title === "Costs") strand.status = "waiting";
      if (strand.title === "Vienna and Graz") strand.activity = "";
    }
  });
  await show(page, "longresearch");
  const team = work(page).getByRole("region", { name: "Assistants" }).getByRole("listitem");
  await expect(team.filter({ hasText: "Waits for its turn" })).toHaveCount(1);
  await expect(team.filter({ hasText: "Waits for its turn" }).locator("[data-state=now]")).toHaveCount(0);
  await expect(team.filter({ hasText: "At work" }).locator("[data-state=now]"), "one that has done nothing yet is told from one that waits").toHaveCount(1);
  await expect(team.locator("[data-state=now]")).toHaveCount(2);
});

test("a direct answer has what was asked, what was said since and its own failed check", async ({ page }) => {
  await changed(page, "oneline", (job) => {
    job.checks = job.checks.map((check, at) => (at === 0 ? { ...check, clause_id: null, required: true, status: "failed", summary: "“Five months” has no source.", accepted_in: null } : check));
    job.commands.push({ ...job.commands[0]!, id: "cmd_since", kind: "steer", text: "In Austria, not in Germany.", status: "received", standing: "in_force", by: "Mara Lindqvist" });
  });
  await show(page, "oneline", isPhone(page) ? "?panel=brief" : "");
  await expect(page.getByText("“Five months” has no source.").filter({ visible: true }).first()).toBeVisible();
  await expect(page.getByText("In Austria, not in Germany.").filter({ visible: true }).first()).toBeVisible();
  await fits(page);
});

test("what somebody else said about a line has their name", async ({ page }) => {
  await changed(page, "justcorrected", (job) => {
    for (const command of job.commands) command.by = "Jun";
  });
  await show(page, "justcorrected", isPhone(page) ? "?panel=brief" : "");
  await asked(page).getByRole("list", { name: "Lines", exact: true }).getByRole("button", { name: /Jun changed this/ }).first().click();
  await expect(asked(page).getByText(/^Jun said:/)).toBeVisible();
  await expect(asked(page).getByText(/^You said:/)).toHaveCount(0);
});

test("somebody without rights reads for whom a job waits, and nowhere that it is for them", async ({ page }) => {
  await changed(page, "letterwaits", (job) => (job.may_answer = ["Mara Lindqvist"]));
  await page.route(/\/api\/session$/, async (route) => {
    const response = await route.fetch();
    const session = (await response.json()) as object;
    await route.fulfill({ response, json: { ...session, person: { id: "prs_ines", name: "Ines", role: "viewer", has_passcode: false } } });
  });
  await page.route(/\/api\/desk$/, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...((await response.json()) as object), attention: [] } });
  });
  await show(page, "letterwaits");
  await expect(head(page)).toContainText("It waits for Mara Lindqvist.");
  await expect(page.getByText("Waiting", { exact: true })).toBeVisible();
  await expect(page.getByText(/for you$/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^(Pause|Stop|Tell Dobby|Say yes or no)/ })).toHaveCount(0);
});

test("a sentence in Arabic begins beside its question", async ({ page }) => {
  test.skip(isPhone(page), "The line is as wide as the screen.");
  await page.route(/\/api\/desk$/, async (route) => {
    const response = await route.fetch();
    const desk = (await response.json()) as { attention: Attention[] };
    for (const item of desk.attention) if (item.question) item.question.why = item.detail = "لم يُذكر الوقت.";
    await route.fulfill({ response, json: desk });
  });
  await show(page, "uaskswhileitworks");
  const why = block(page).getByText("لم يُذكر الوقت.");
  await expect(why).toBeVisible();
  expect((await why.boundingBox())!.width).toBeLessThan(400);
});

test("words that Dobby has not read yet stand under the lines, and can be taken back", async ({ page }) => {
  await show(page, "justcorrected");
  if (!isPhone(page)) await expect(asked(page).getByText("And Ayşe is vegan.")).toBeVisible();
  await expect(page.getByText("You added this. Dobby reads it next.").filter({ visible: true })).toHaveCount(1);
  const sent = page.waitForRequest((request) => request.method() === "PATCH");
  await page.getByRole("button", { name: "Take it back: And Ayşe is vegan." }).filter({ visible: true }).click();
  expect((await sent).postDataJSON()).toEqual({ withdrawn: true });
  await expect(page.getByRole("button", { name: "Take it back: And Ayşe is vegan." })).toHaveCount(0);
});

test("a passage that was corrected says that it is from before, until the next version is there", async ({ page }) => {
  let isNext = false;
  await page.route(/\/api\/jobs\/job_justcorrected$/, async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as JobDetail;
    const [file] = job.deliverables;
    if (isNext) file!.versions[0]!.created_at = "2026-12-30T10:40:00Z";
    await route.fulfill({ response, json: job });
  });
  await show(page, "justcorrected");
  const note = work(page).getByText("Dobby has read it. This text is from before.");
  await expect(note).toBeVisible();
  await expect(work(page)).toContainText("Two of us are in wheelchairs, so no canoes.");
  isNext = true;
  await page.reload();
  await expect(work(page).getByRole("heading", { name: "12 June" })).toBeVisible();
  await expect(note).toHaveCount(0);
});

test("a job that is stuck says so once, and what else to try can be told", async ({ page }) => {
  await show(page, "stuck");
  await expect(head(page)).toContainText("Dobby is stuck: nothing new for 7 minutes.");
  await expect(page.getByText(/at work/)).toHaveCount(0);
  const stuck = page.getByRole("region", { name: "What else could Dobby try?" });
  await expect(stuck).toContainText("Searching the web keeps giving the same result.");
  await stuck.getByRole("button", { name: "Say what else to try" }).click();
  await expect(page.getByRole("region", { name: "Tell Dobby" }).getByRole("textbox")).toBeFocused();
});

test("an assistant is told something, or stopped, where its name stands", async ({ page }) => {
  await show(page, "longresearch");
  const assistants = work(page).getByRole("region", { name: "Assistants" });
  await expect(assistants.getByRole("button", { name: "Stop it" })).toHaveCount(0);
  await assistants.getByRole("button", { name: "Costs", exact: true }).click();
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().includes("/strands/"));
  await assistants.getByRole("button", { name: "Stop it" }).click();
  await sent;
  await expect(assistants.getByRole("button", { name: "Costs", exact: true })).toHaveCount(0);
  await expect(assistants.getByRole("heading", { name: "Costs" })).toBeVisible();
});

test("a file is a draft until the job has ended", async ({ page }) => {
  await show(page, "coderepair");
  await expect(page.getByRole("tab").first()).toContainText("draft");
  await open(page, "/jobs/job_roof");
  await expect(page.getByRole("tab").first()).toBeVisible();
  await expect(page.getByRole("tab", { name: /draft/ })).toHaveCount(0);
});

test("the words that a check found wrong are marked in the work, with the line they fail", async ({ page }) => {
  await changed(page, "justcorrected", (job) => {
    const line = job.brief.clauses[0]!;
    const check = job.checks.find((each) => each.clause_id === line.id)!;
    Object.assign(check, { status: "failed", required: true, accepted_in: null, summary: "The boat is too early.", proofs: [{ label: "Where", kind: "text", content: "10:00 to 13:00 canoe tour.", deliverable_id: null, version: null, page: null }] });
  });
  await show(page, "justcorrected");
  await expect(work(page).locator("[data-wrong]").first()).toContainText("canoe tour");
  await expect(work(page).getByText("Line 1 is not met.")).toBeVisible();
  await expect(work(page), "what is wrong stands beside the line").not.toContainText("The boat is too early.");
});

test("two long names of files share the line, and each says that it is cut", async ({ page }) => {
  await changed(page, "usecondrepair", (job) => {
    const [file] = job.deliverables;
    job.deliverables = [{ ...file!, title: "Leistungsbeschreibung mit Baubeschreibung" }, { ...file!, id: "dlv_second", title: "Massenermittlung und Kostenrahmen nach DIN 276" }];
  });
  await show(page, "usecondrepair");
  const line = page.getByRole("tablist", { name: "Files" });
  await expect(line.getByRole("tab")).toHaveCount(2);
  expect(await line.evaluate(({ scrollWidth, clientWidth }) => scrollWidth - clientWidth)).toBeLessThanOrEqual(1);
  if (!isPhone(page)) {
    await page.getByRole("button", { name: "All 2 files" }).click();
    await expect(page.getByRole("dialog").getByText("Massenermittlung und Kostenrahmen nach DIN 276")).toBeVisible();
  }
});

test("a file is only called not begun where another one is made", async ({ page }) => {
  for (const made of [1, 0]) {
    await changed(page, "usecondrepair", (job) => {
      const [file] = job.deliverables;
      job.deliverables = [{ ...file!, title: "Comparison", current_version: made }, { ...file!, id: "dlv_second", title: "Letter", current_version: 0 }];
    });
    await show(page, "usecondrepair");
    await expect(page.getByRole("tab", { name: /Letter/ })).toHaveText(made ? /not begun/ : /^Letter$/);
  }
});

test("a question is answered before a paused job goes on, and only one step is filled", async ({ page }) => {
  const paused: { commands: JobDetail["commands"] } = { commands: [] };
  await changed(page, "upaused", (job) => (paused.commands = job.commands));
  await show(page, "upaused");
  await expect(page.getByRole("button", { name: "Go on", exact: true })).toBeVisible();
  const filled = () => page.getByRole("button", { name: "Go on", exact: true }).evaluate((button) => getComputedStyle(button).backgroundColor);
  const alone = await filled();
  await changed(page, "uaskswhileitworks", (job) => Object.assign(job, { status: "paused", commands: paused.commands }));
  await show(page, "uaskswhileitworks");
  await expect(head(page)).toContainText("Answer them, then press Go on.");
  expect(await filled()).not.toBe(alone);
});

test("a paused job goes on from beside the word that says so", async ({ page }) => {
  await show(page, "upaused");
  await expect(head(page)).toContainText("It stays paused until somebody presses Go on.");
  const sent = page.waitForRequest((request) => request.url().endsWith("/commands") && request.method() === "POST");
  await expect(page.getByRole("button", { name: "Go on", exact: true })).toHaveCount(1);
  await page.getByRole("button", { name: "Go on", exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ kind: "resume" });
  await expect(page.getByRole("button", { name: "Go on", exact: true })).toHaveCount(0);
});

test("a picture that is drawn in words opens as the picture, and its code is one press away", async ({ page }) => {
  await show(page, "upicture");
  const picture = work(page).getByRole("img", { name: "Always descaling" });
  await expect(picture).toBeVisible();
  expect(await picture.evaluate((each: HTMLImageElement) => each.naturalWidth)).toBeGreaterThan(0);
  await expect(work(page)).not.toContainText("<svg");
  // All of it is on the screen at once.
  if (!isPhone(page)) await expect(picture).toBeInViewport({ ratio: 0.99 });
  if (isPhone(page)) await page.getByRole("button", { name: /^(More|Version 2)$/ }).click();
  else await page.getByRole("button", { name: "Version 2", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: /code/i }).click();
  await expect(work(page)).toContainText("<svg");
});

test("source that is no prose is not shown while it is made, and the work before it stays", async ({ page }) => {
  for (const job of ["newpage", "newslides", "newpicture", "newcode"]) {
    await show(page, job);
    await expect(head(page)).toContainText("The first version is being made now.");
    await expect(page.getByRole("tab")).toContainText("being made");
    await expect(work(page)).toContainText("Found so far");
    await expect(work(page)).not.toContainText(/<svg|<!doctype|def total|# Three shifts/);
  }
  await show(page, "pictureagain");
  await expect(head(page)).toContainText("A new version is being made now.");
  await expect(work(page).getByRole("img")).toBeVisible();
  await show(page, "oneline");
  await expect(work(page), "an answer is read as it comes").toContainText("Five months, to the end of a calen");
});

test("the right column gives its room to the work while it has nothing to show", async ({ page }) => {
  test.skip(isPhone(page), "One column.");
  await show(page, "laterround");
  await expect(work(page)).toBeVisible();
  const [edge, narrow] = [await left(work(page)), (await work(page).boundingBox())!.width];
  await show(page, "coderepair");
  await expect(work(page)).toBeVisible();
  expect(await left(work(page))).toBe(edge);
  expect((await work(page).boundingBox())!.width).toBeGreaterThan(narrow + 200);
  // A passage that is pressed stays in sight when the column comes back.
  await show(page, "fourteenlines");
  const passage = page.locator('span[data-claim="3"]').first();
  await passage.scrollIntoViewIfNeeded();
  await passage.click();
  await expect(page.getByRole("region", { name: "Why", exact: true })).toBeVisible();
  await expect(passage).toBeInViewport();
  expect(await left(work(page))).toBe(edge);
});

test("from the work to its end nothing moves sideways", async ({ page }) => {
  const places = async () => {
    await expect(work(page)).toBeVisible();
    return [
      await left(page.getByRole("heading", { level: 1 })),
      await left(page.getByRole("tab").first()),
      await left(page.locator("[data-from]").first()),
      ...(isPhone(page) ? [] : [await left(asked(page).getByText("Says that the lease ends on 30 June")), await left(asked(page).getByRole("list", { name: "How the lines stand" }))]),
    ];
  };
  await show(page, "letterwaits");
  const before = await places();
  await show(page, "letterends");
  expect(await places()).toEqual(before);
  if (isPhone(page)) {
    expect(await top(page.locator("[data-from]").first())).toBeLessThanOrEqual(580);
    await expect(page.getByRole("button", { name: /^Asked for/ })).toContainText("3 of 3 met");
  } else await expect(asked(page).getByRole("list", { name: "How the lines stand" }).getByRole("listitem")).toHaveText(["3 met", "1 needs no check"]);
});

test("every check stands behind Details, with who judged it, and leads to its reason", async ({ page }) => {
  await show(page, "fourteenlines", isPhone(page) ? "?panel=limits" : "");
  const foot = page.getByRole("region", { name: "Limits" });
  if (!isPhone(page)) await foot.getByRole("button", { name: "All limits" }).click();
  const every = page.getByRole("region", { name: "Every check" });
  await expect(every.getByRole("heading", { name: /^Not met: 2/ })).toBeVisible();
  await accessible(page);
  await every.getByRole("listitem").first().getByRole("button").click();
  await expect(page).toHaveURL(/check=/);
});
