import type { Locator, Page, Response } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

const line = (page: Page, number: number) => page.getByLabel(`Line ${number} of the brief`);
const material = (page: Page) => page.getByRole("list", { name: "Material" });
const CODE = Array.from({ length: 1_000 }, (_, index) => `def load_${index}(path):\n\trates = {}\n\treturn rates[path]`).join("\r\n");
const TRACE = 'Traceback (most recent call last):\n  File "load.py", line 88, in <module>\n    rates[k]\nKeyError: \'NW\'';

/** Pastes as a person does, through the clipboard's event, and says how long the page was busy with it. */
async function paste(field: Locator, text: string): Promise<number> {
  await field.focus();
  return field.evaluate((area, words) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", words);
    const started = performance.now();
    const event = new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true });
    if (area.dispatchEvent(event)) document.execCommand("insertText", false, words);
    return performance.now() - started;
  }, text);
}

const give = (page: Page, names: readonly string[]) =>
  page.getByLabel("Add files").setInputFiles(names.map((name) => ({ name, mimeType: "application/octet-stream", buffer: Buffer.from("a,b\n1,2") })));

/** What the server has now, because a browser does not show a test the bytes that it sends. */
async function contentOf(page: Page, arrived: Response): Promise<string> {
  const { id } = (await arrived.json()) as { id: string };
  return page.evaluate(async (file) => (await fetch(`/api/files/${file}/content`)).text(), id);
}

/** On a phone it stands under the opened row. */
async function remove(page: Page, name: string): Promise<void> {
  if (isPhone(page)) await page.getByRole("button", { name, exact: true }).click();
  await page.getByRole("button", { name: `Remove ${name}` }).click();
}

const sentJob = (page: Page) => page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/jobs"));

test("a question, a program and what it stopped with are told apart, and one undo takes all of it back", async ({ page }) => {
  await open(page, "/new");
  const program = "import csv\n\n\ndef load(path):\n    rates = {}\n    return rates[path]\n\n\nprint(load('NW'))\n";
  const trace = "Traceback (most recent call last):\n  File \"rates.py\", line 9, in <module>\n    print(load('NW'))\nKeyError: 'NW'";
  await paste(line(page, 1), `Why does it stop? Please repair it.\n\n${program}\n${trace}`);
  await expect(line(page, 1)).toHaveValue("Why does it stop? Please repair it.");
  await expect(material(page).getByRole("button", { name: "A, rates.py", exact: true })).toBeVisible();
  await expect(material(page).getByRole("button", { name: "B, pasted-error.txt", exact: true })).toBeVisible();
  await expect(material(page)).not.toContainText("add the program too");
  await line(page, 1).press("Control+z");
  await expect(material(page)).toBeHidden();
  await expect(line(page, 1)).toHaveValue("");
});

for (const theme of ["light", "dark"] as const) {
  test(`everything that can be handed over is accessible and fits, ${theme}`, async ({ page }) => {
    test.slow();
    await open(page, "/new", { theme });
    await line(page, 1).fill("Present it to the board in our look");
    await paste(line(page, 1), CODE);
    await give(page, ["Board deck.pptx", "scan.pdf", "sales.csv", "shop.zip", "yard.png"]);
    for (const name of ["pasted-code.py", "Board deck.pptx", "scan.pdf", "sales.csv", "shop.zip", "yard.png"]) await material(page).getByRole("button", { name: new RegExp(`^\\w, ${name.replace(".", "\\.")}$`) }).click();
    await expect(page.getByText("Two columns")).toBeVisible();
    await expect(page.getByText("shop/manage.py")).toBeVisible();
    await expect(page.getByRole("img", { name: "yard.png" })).toBeVisible();
    await accessible(page);
    await fits(page);
    await material(page).getByRole("button", { name: /Board deck\.pptx: Copy its look, guessed by Dobby/ }).click();
    await expect(page.getByText("Its words and figures stay out.")).toBeVisible();
    await accessible(page);

    await open(page, `/jobs/job_fares${isPhone(page) ? "?panel=brief" : ""}`, { theme });
    const brief = page.getByRole("region", { name: /^What (you|was) asked for$/ });
    for (const name of ["A, pasted-code.py", "B, Board deck May.pptx", "D, House rules for slides.docx", "E, fares.zip"]) await brief.getByRole("button", { name }).click();
    await expect(brief.getByText("One message to a slide.")).toBeVisible();
    await expect(brief.getByText("Reading its look")).toHaveCount(0);
    await accessible(page);
    await fits(page);
  });
}

test("a pasted program becomes one row at once, and nothing in it changes", async ({ page }) => {
  await open(page, "/new");
  const arrived = page.waitForResponse((response) => response.url().includes("/api/files?name=pasted-code.py&how=pasted"));
  expect(await paste(line(page, 1), CODE)).toBeLessThan(200);
  await expect(material(page).getByRole("listitem")).toHaveCount(1);
  await expect(line(page, 1)).toBeFocused();
  await expect(line(page, 1)).toHaveValue("");
  await expect(line(page, 2)).toHaveCount(0);
  expect(await contentOf(page, await arrived)).toBe(CODE);
});

test("a file is still there after reloading, also without a word", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["rota.csv"]);
  await expect(page.getByRole("button", { name: "A, rota.csv", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "A, rota.csv", exact: true })).toBeVisible();
});

test("Ctrl+Z takes back what was typed as one, and a paste only while it is the last thing that was done", async ({ page }) => {
  await open(page, "/new");
  const arrived = page.waitForResponse((response) => response.url().includes("/api/files?name="));
  await paste(line(page, 1), CODE);
  await arrived;
  await page.keyboard.type("Fix the rate for the depot");
  // The first letter counts apart, because it makes other things on the page change.
  await page.keyboard.press("Control+z");
  await page.keyboard.press("Control+z");
  await expect(line(page, 1)).toHaveValue("");
  await expect(material(page).getByRole("listitem")).toHaveCount(1);
});

test("Ctrl+Z right after a paste takes back all of it, and nothing before it", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).fill("Before");
  await line(page, 1).press("End");
  await paste(line(page, 1), `Why does this fail? Please fix it.\n\n${TRACE}`);
  await expect(line(page, 1)).toHaveValue("BeforeWhy does this fail? Please fix it.");
  await remove(page, "A, pasted-error.txt");
  await line(page, 1).press("Control+z");
  await expect(line(page, 1)).toHaveValue(/Please fix it\.$/); // the file is gone already, and the words were not asked about
  await line(page, 1).fill("Before");
  await line(page, 1).press("End");
  await paste(line(page, 1), `Why does this fail? Please fix it.\n\n${TRACE}`);
  await page.keyboard.press("Control+z");
  await expect(line(page, 1)).toHaveValue("Before");
  await expect(material(page)).toHaveCount(0);
});

test("a question goes on the line, and the error pasted with it into a file that can go back", async ({ page }) => {
  await open(page, "/new");
  await paste(line(page, 1), `Why does this fail? Please fix it.\n\n${TRACE}`);
  await expect(line(page, 1)).toHaveValue("Why does this fail? Please fix it.");
  await expect(material(page).getByText("pasted-error.txt")).toBeVisible();
  await expect(material(page).getByText("add the program too")).toBeVisible();
  await page.getByRole("button", { name: "Put it back as text" }).click();
  await expect(material(page)).toHaveCount(0);
  await expect(line(page, 2)).toHaveValue('File "load.py", line 88, in <module>');
});

test("a pasted letter can be used as the brief, and corrected before it is sent", async ({ page }) => {
  await open(page, "/new");
  await paste(line(page, 1), "Hi Ana,\n\nplease compare the two depots.\nUse the June figures.\n\nThanks,\nJo");
  await page.getByRole("button", { name: "A, pasted-message.txt", exact: true }).click();
  await page.getByRole("button", { name: "Read, edit or rename it" }).click();
  await page.getByLabel("Text", { exact: true }).fill("Compare the two depots.\nUse the July figures.");
  await accessible(page);
  await page.getByLabel("Name", { exact: true }).fill("ana.txt");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(material(page).getByText("ana.txt")).toBeVisible();
  await page.getByRole("button", { name: "Use these as the lines of the brief" }).first().click();
  await expect(line(page, 2)).toHaveValue("Use the July figures.");
  await expect(material(page)).toHaveCount(0);
});

test("one line and a short list are pasted as words", async ({ page }) => {
  await open(page, "/new");
  await page.getByRole("heading", { level: 1 }).click(); // no field has the caret
  await page.locator("body").evaluate((body) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", "- A paper on charging\n- Ten pages at most");
    body.dispatchEvent(new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true }));
  });
  await expect(line(page, 2)).toHaveValue("Ten pages at most");
  await expect(material(page)).toHaveCount(0);
});

test("sixty files are eight rows, what was not read is named, and one use holds for all of them", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).fill("Summarise these");
  await give(page, Array.from({ length: 60 }, (_, index) => (index === 20 ? "scan of May.pdf" : index === 40 ? "locked.pdf" : `letter ${index}.pdf`)));
  await expect(material(page).getByRole("listitem")).toHaveCount(8);
  await expect(page.getByText("Look at scan of May.pdf and locked.pdf.")).toBeVisible();
  await page.getByRole("button", { name: "A, letter 0.pdf: Take facts from it" }).focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("For all 60 like this that came together").press("Space");
  await page.getByRole("button", { name: /^Know it, do not quote it/ }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Show all 60" }).click();
  await expect(material(page).getByRole("listitem")).toHaveCount(60);
  await expect(page.getByRole("button", { name: /: Know it, do not quote it$/ })).toHaveCount(60);
  await page.getByRole("button", { name: "B, letter 1.pdf: Know it, do not quote it" }).click();
  await page.getByRole("button", { name: /^Take facts from it/ }).click();
  await expect(page.getByRole("button", { name: /: Know it, do not quote it$/ })).toHaveCount(59);
});

test("a letter stays with its file when another is removed", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["one.csv", "two.csv"]);
  await remove(page, "A, one.csv");
  await expect(page.getByRole("button", { name: "B, two.csv", exact: true })).toBeVisible();
  await give(page, ["three.csv"]);
  await expect(page.getByRole("button", { name: "C, three.csv", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Say what Dobby should do with B.");

  // The words mean B by its letter, so B has to be the same file in the job.
  await line(page, 1).fill("Change B and keep C as background");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/jobs\/job_/);
  if (isPhone(page)) await page.getByRole("button", { name: /^Asked for/ }).click();
  const brief = page.getByRole("region", { name: /^What (you|was) asked for$/ });
  await expect(brief.getByRole("button", { name: "B, two.csv", exact: true })).toBeVisible();
  await expect(brief.getByRole("button", { name: "C, three.csv", exact: true })).toBeVisible();
});

test("what looks like a secret goes to the models only when the person says so", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).fill("Say what this project does");
  await give(page, ["fares.zip"]);
  await expect(page.getByText("Hidden from the models.")).toBeVisible();
  await page.getByRole("button", { name: "A, fares.zip", exact: true }).click();
  const allow = page.getByLabel("Show these values to the models");
  await expect(allow).not.toBeChecked();
  await allow.check();
  await expect(page.getByText("Hidden from the models.")).toHaveCount(0);
  const sent = sentJob(page);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ materials: [{ letter: "A", show_secrets: true }] });
});

test("an earlier request keeps its letters, and what took a file's place has the letter of that file", async ({ page }) => {
  await page.route("**/api/jobs/job_fares", async (route) => {
    const response = await route.fetch();
    const job = (await response.json()) as { materials: { letter: string; replaced_by: string | null }[] };
    const by = (letter: string) => job.materials.find((each) => each.letter === letter)!;
    by("B").replaced_by = "E";
    job.materials = job.materials.filter(({ letter }) => letter !== "C");
    await route.fulfill({ response, json: job });
  });
  await open(page, "/new?from=job_fares");
  await expect(material(page).getByRole("listitem")).toHaveText([/^A\s*pasted-code\.py/, /^B\s*fares\.zip/, /^D\s*House rules for slides\.docx/]);
  await give(page, ["new.csv"]);
  await expect(page.getByRole("button", { name: "E, new.csv", exact: true })).toBeVisible();
});

test("words that point both ways bring one offer, and the job starts without an answer", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["Board deck.pptx"]);
  await line(page, 1).fill("Update this deck in our look");
  await expect(page.getByText("Change A, or make a new deck that looks like it?")).toBeVisible();
  await expect(page.getByText("If you start now, Dobby makes a new deck that looks like it.")).toBeVisible();
  const sent = sentJob(page);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject({ materials: [{ guess: "look" }] });
});

test("four lines and Ctrl+Enter start a job, and nothing about material is in the way", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).focus();
  await page.keyboard.type("One");
  for (const words of ["Two", "Three", "Four"]) {
    await page.keyboard.press("Enter");
    await page.keyboard.type(words);
  }
  const sent = sentJob(page);
  await page.keyboard.press("Control+Enter");
  expect((await sent).postDataJSON()).toMatchObject({ request: "One\nTwo\nThree\nFour", materials: [] });
  await expect(page).toHaveURL(/\/jobs\/job_/);
});

test("a file that was refused is not offered to be sent again, and one that was lost is", async ({ page }) => {
  await open(page, "/new");
  await page.route("**/api/files?name=empty.csv**", (route) => route.fulfill({ status: 422, json: { error: { code: "invalid", message: "empty.csv is empty. Choose another file.", detail: {} } } }));
  await page.route("**/api/files?name=lost.csv**", (route) => route.abort());
  await give(page, ["empty.csv"]);
  await expect(page.getByText("empty.csv is empty.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await give(page, ["lost.csv"]);
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible(); // it has been lost by now
  await page.unroute("**/api/files?name=lost.csv**");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("button", { name: "B, lost.csv", exact: true })).toBeVisible();
});

test("Start waits for what is on its way", async ({ page }) => {
  await open(page, "/new");
  const { promise: held, resolve: arrive } = Promise.withResolvers<void>();
  await page.route("**/api/files?**", async (route) => {
    await held;
    await route.continue();
  });
  await line(page, 1).fill("Tidy the rota");
  await give(page, ["rota.csv"]);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByText("It starts as soon as the file has arrived.")).toBeVisible();
  const sent = sentJob(page);
  arrive();
  expect(((await sent).postDataJSON() as { materials: unknown[] }).materials).toHaveLength(1);
});

test("a job that waits for a file is started once, also when somebody goes to another page meanwhile", async ({ page }) => {
  await open(page, "/new");
  const { promise: held, resolve: arrive } = Promise.withResolvers<void>();
  await page.route("**/api/files?**", async (route) => {
    await held;
    await route.continue();
  });
  const jobs: string[] = [];
  page.on("request", (request) => request.method() === "POST" && request.url().endsWith("/api/jobs") && jobs.push(request.url()));
  await line(page, 1).fill("Tidy the rota");
  await give(page, ["rota.csv"]);
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await page.getByRole("link", { name: "Dobby" }).click();
  await expect(page.getByRole("button", { name: "Start", exact: true })).toBeDisabled();
  arrive();
  await expect(page).toHaveURL(/\/jobs\/job_/);
  expect(jobs).toHaveLength(1);
});

test("a use is for one file, also when others like it came with it", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["Trial report.docx", "House rules.docx"]);
  await page.getByRole("button", { name: "B, House rules.docx: Take facts from it" }).click();
  await page.getByRole("button", { name: "Something else" }).click();
  await page.getByRole("button", { name: /^Follow its rules/ }).click();
  await expect(page.getByRole("button", { name: "B, House rules.docx: Follow its rules" })).toBeVisible();
  await expect(page.getByRole("button", { name: "A, Trial report.docx: Take facts from it" })).toBeVisible();
});

test("one use for all that came together is only for things of the same kind", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["Board deck.pptx", "sales.csv", "costs.csv"]);
  await page.getByRole("button", { name: "B, sales.csv: Take facts from it" }).click();
  await page.getByLabel("For all 2 like this that came together").check();
  await page.getByRole("button", { name: /^Know it, do not quote it/ }).click();
  await expect(page.getByRole("button", { name: "C, costs.csv: Know it, do not quote it" })).toBeVisible();
  await expect(page.getByRole("button", { name: "A, Board deck.pptx: Take facts from it" })).toBeVisible();
});

test("why it cannot start is in view", async ({ page }) => {
  await open(page, "/new");
  await give(page, ["rota.csv"]);
  await line(page, 1).fill("Tidy the rota");
  await page.getByRole("button", { name: "Start later, or repeat" }).click();
  await page.getByRole("button", { name: "Set up this work" }).click();
  const [said, start] = [await page.getByRole("alert").boundingBox(), await page.getByRole("button", { name: "Set up this work" }).boundingBox()];
  expect(said!.y + said!.height).toBeLessThanOrEqual(start!.y);
});

test("a folder with a program becomes one project, without what it can make again", async ({ page }) => {
  test.skip(isPhone(page), "A phone has no folders");
  await open(page, "/new");
  const dropped = await page.evaluateHandle(() => {
    /* oxlint-disable unicorn/consistent-function-scoping -- this runs in the page */
    const file = (name: string) => ({ isDirectory: false, name, file: (done: (file: File) => void) => done(new File(["print(1)"], name)) });
    const folder = (name: string, entries: unknown[]) => ({
      isDirectory: true,
      name,
      createReader: () => ({ readEntries: (done: (entries: unknown[]) => void) => done(entries.splice(0)) }),
    });
    return folder("shop", [file("app.py"), folder("node_modules", [file("junk.js")]), folder("src", [file("fares.py")])]);
  });
  const arrived = page.waitForResponse((response) => response.url().includes("name=shop.zip&how=folder"));
  await expect(line(page, 1)).toBeVisible();
  await page.evaluate((entry) => {
    const event = new Event("drop", { bubbles: true, cancelable: true });
    const dataTransfer = { types: ["Files"], files: [new File([], "shop")], items: [{ kind: "file", webkitGetAsEntry: () => entry }] };
    Object.defineProperty(event, "dataTransfer", { value: dataTransfer });
    document.querySelector("form")!.dispatchEvent(event);
  }, dropped);
  const zip = await contentOf(page, await arrived);
  expect(zip).toContain("shop/src/fares.py");
  expect(zip).not.toContain("junk.js");
  await expect(material(page).getByText("Without node_modules.")).toBeVisible();
  await expect(page.getByText("Dobby did not answer")).toHaveCount(0);
});

test("on a phone Start is in reach and every use can be tapped", async ({ page }) => {
  test.skip(!isPhone(page), "Only a phone has a thumb");
  await open(page, "/new");
  await give(page, ["a.csv", "b.csv", "c.csv", "d.csv", "e.csv", "f.csv"]);
  await expect(material(page).getByRole("button", { name: /Take facts/ })).toHaveCount(6);
  await expect(page.getByRole("button", { name: "Start", exact: true })).toBeInViewport({ ratio: 1 });
  for (const use of await material(page).getByRole("button", { name: /Take facts/ }).all()) expect((await use.boundingBox())!.height).toBeGreaterThanOrEqual(44);
});

test("a long paste becomes a file in every other field too", async ({ page }) => {
  const tell = async (path: string, name: string, act: string, kind: string) => {
    await open(page, `${path}${isPhone(page) ? "?panel=instruct" : ""}`);
    const dock = page.getByRole("region", { name });
    await paste(dock.getByRole("textbox").first(), `Please look at this new error.\n\n${TRACE}`);
    await expect(dock.getByRole("textbox").first()).toHaveValue("Please look at this new error.");
    await expect(dock.getByText("pasted-error.txt")).toBeVisible();
    if (kind === "revise") {
      // An error alone says nothing of what to do. The field says so, beside a button that waits.
      await dock.getByRole("textbox").first().fill("");
      await expect(dock.getByPlaceholder("Say what to do with it, to go on")).toBeVisible();
      await expect(dock.getByRole("button", { name: act, exact: true })).toBeDisabled();
      await dock.getByRole("textbox").first().fill("Please look at this new error.");
    }
    const sent = page.waitForRequest((request) => request.url().endsWith("/commands"));
    await dock.getByRole("button", { name: act, exact: true }).click();
    const command = (await sent).postDataJSON() as { kind: string; materials: unknown[] };
    expect(command.kind).toBe(kind);
    expect(command.materials).toHaveLength(1);
    await expect(dock.getByRole("list", { name: "Material" })).toHaveCount(0);
  };
  await tell("/jobs/job_depot", "Tell Dobby", "Send", "steer");
  await tell("/jobs/job_timetable", "Go on with this job", "Start round 2", "revise");

  await open(page, "/");
  await page.getByRole("button", { name: "Another answer" }).click();
  await paste(page.getByLabel("Your answer"), CODE);
  await expect(page.getByText("pasted-code.py")).toBeVisible();
  await page.getByLabel("Your answer").fill("See the program");
  const answered = page.waitForRequest((request) => request.url().endsWith("/answer"));
  await page.getByRole("button", { name: "Send this answer" }).click();
  expect(((await answered).postDataJSON() as { materials: unknown[] }).materials).toHaveLength(1);

  await open(page, `/jobs/job_depot?clause=cl_7${isPhone(page) ? "&panel=brief" : ""}`);
  const brief = page.getByRole("region", { name: /^What (you|was) asked for$/ });
  await brief.getByRole("button", { name: "Correct it" }).click();
  await paste(brief.getByRole("textbox"), CODE);
  const added = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/materials"));
  await brief.getByRole("button", { name: "Save this line" }).click();
  await added;
  await expect(brief.getByRole("button", { name: /^\w, pasted-code\.py$/ })).toBeVisible();
});

test("a job at work takes a file without a word, and another in place of one it has", async ({ page }) => {
  await open(page, `/jobs/job_fares${isPhone(page) ? "?panel=brief" : ""}`);
  const brief = page.getByRole("region", { name: /^What (you|was) asked for$/ });
  await brief.getByRole("button", { name: "A, pasted-code.py" }).click();
  await brief.getByLabel("Use another file instead").setInputFiles({ name: "fares.py", mimeType: "text/x-python", buffer: Buffer.from("x = 1\n") });
  const dock = page.getByRole("region", { name: "Tell Dobby" });
  await expect(dock.getByText("Instead of A.")).toBeVisible();
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/materials"));
  await dock.getByRole("button", { name: "Send", exact: true }).click();
  expect((await sent).postDataJSON()).toMatchObject([{ replaces: "A" }]);
  if (isPhone(page)) await page.getByRole("navigation", { name: "Beside the sheet" }).getByRole("button", { name: /^Asked for/ }).click();
  await expect(brief.getByText("F is used instead.")).toBeVisible();
});
