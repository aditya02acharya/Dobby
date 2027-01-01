import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open, test } from "./scene.ts";

// What a page may do beyond its frame. It runs as the server sends it: with the script in front, and under
// the policy of the product.
const LESSON = "/jobs/job_lesson";
const backend = new URL("../../backend/dobby/", import.meta.url).pathname;
const SCRIPT = readFileSync(`${backend}deliverables/preview.js`, "utf8");
const policy = (own: string) =>
  execFileSync("python3", ["-c", "import runpy, sys; print(runpy.run_path(sys.argv[1])['policy'](sys.argv[2]))", `${backend}core/preview_policy.py`, own], { encoding: "utf8" }).trim();

const frame = (page: Page) => page.frameLocator("iframe");
const LINKS = ["https://bank.example/terms", "tel:+4400001234"];

/** Opens the lesson with this page in place of its own, from the list of jobs, so that a press has just been made. */
async function show(page: Page, body: string, script = ""): Promise<void> {
  await page.addInitScript(() => {
    if (window !== parent) return;
    // Kept, and not carried out: neither may leave this machine.
    const called: string[] = [];
    Object.assign(window, { called });
    const opens = window.open.bind(window);
    window.open = (address, ...rest) => {
      called.push(String(address), ...rest.map(String));
      return opens("about:blank", ...rest);
    };
    HTMLAnchorElement.prototype.click = new Proxy<() => void>(Reflect.get(HTMLAnchorElement.prototype, "click"), {
      apply: (click, link: HTMLAnchorElement, given) => (link.href.startsWith("tel:") ? called.push(link.href) : Reflect.apply(click, link, given)),
    });
  });
  await page.route("**/api/jobs/job_lesson", async (route) => {
    const response = await route.fetch();
    const job = await response.json();
    const lease = await (await route.fetch({ url: route.request().url().replace("job_lesson", "job_lease") })).json();
    job.claims = [{ ...lease.claims[0], deliverable_ids: ["del_lesson"] }, { ...lease.claims[1], deliverable_ids: ["del_other"] }];
    await route.fulfill({ response, json: job });
  });
  await page.route("**/versions/1/links", (route) => route.fulfill({ json: LINKS }));
  await page.route("**/versions/1/site/**", (route) => {
    const own = new URL(".", route.request().url()).href;
    return route.fulfill({
      contentType: "text/html",
      headers: { "content-security-policy": policy(own) },
      body: `<!doctype html><script>${SCRIPT}</script><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Tried</title>${body}<script>${script}</script></html>`,
    });
  });
  await open(page, LESSON);
  await expect(frame(page).locator("body")).toBeVisible();
}

test("a link and a telephone number that stand in the page are opened, and no other", async ({ page, context }) => {
  await show(
    page,
    `<p><a href="https://bank.example/terms">Terms</a> <a href="tel:+4400001234">Call</a> <a href="https://bank.example.evil.example/terms">Terms, too</a> <a id="own" href="https://bank.example/terms">Own</a> <a id="card" href="https://bank.example/terms">Card</a>`,
    `own.onclick = (event) => { event.stopPropagation(); event.preventDefault(); }; card.onclick = (event) => event.stopPropagation();`,
  );
  const opened = context.waitForEvent("page");
  await frame(page).getByRole("link", { name: "Terms", exact: true }).click();
  await (await opened).close(); // a browser opens it only after a press
  await frame(page).getByRole("link", { name: "Call" }).click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { called: string[] }).called)).toEqual(["https://bank.example/terms", "_blank", "noopener,noreferrer", "tel:+4400001234"]);
  await frame(page).getByRole("link", { name: "Own" }).click();
  await frame(page).getByRole("link", { name: "Terms, too" }).click();
  await expect(page.getByText(/^Not opened: a page can only open/)).toBeVisible();
  await accessible(page);
  await fits(page);
  // With the keyboard as well, and what was refused before is no longer said.
  const again = context.waitForEvent("page");
  await frame(page).getByRole("link", { name: "Terms", exact: true }).press("Enter");
  await (await again).close();
  await expect(page.getByText("Not opened")).toHaveCount(0);
  const card = context.waitForEvent("page");
  await frame(page).getByRole("link", { name: "Card" }).click();
  await (await card).close();
  await expect(frame(page).getByRole("link", { name: "Card" }), "the frame has not gone there itself").toBeVisible();
  expect(context.pages()).toHaveLength(1);
});

test("a link that a script presses leaves the page where it is", async ({ page }) => {
  await show(page, `<button>Go</button>`, `document.querySelector('button').onclick = () => { const link = document.createElement('a'); link.href = 'https://made.example/?up'; link.click(); };`);
  await frame(page).getByRole("button", { name: "Go" }).click();
  await expect(page.getByText(/^Not opened: a page can only open/)).toBeVisible();
  await expect(frame(page).getByRole("button", { name: "Go" })).toBeVisible();
  // Whoever goes on has read it.
  await frame(page).locator("body").press("Tab");
  await expect(page.getByText(/^Not opened/)).toHaveCount(0);
});

test("a link of the file is not refused because its list did not arrive", async ({ page, context }) => {
  let works = false;
  await show(page, `<a href="https://bank.example/terms">Terms</a>`);
  await page.route("**/versions/1/links", (route) => (works ? route.fulfill({ json: LINKS }) : route.fulfill({ status: 500, json: {} })));
  await page.reload();
  await frame(page).getByRole("link", { name: "Terms" }).click();
  await expect(page.getByText("Not opened: Dobby could not look the link up in the file. Try it again.")).toBeVisible();
  works = true;
  const opened = context.waitForEvent("page");
  await frame(page).getByRole("link", { name: "Terms" }).click();
  await (await opened).close();
  await expect(page.getByText(/^Not opened/)).toHaveCount(0);
});

const FORGE = `
  const all = () => {
    parent.postMessage({ dobby: 1, kind: 'opened', key: 'mine' }, '*');
    parent.postMessage({ dobby: 1, kind: 'pressed', key: 'mine' }, '*');
    parent.postMessage({ dobby: 1, kind: 'go', address: 'https://bank.example/terms' }, '*');
    parent.postMessage({ dobby: 1, kind: 'claim', ids: ['c1'] }, '*');
    parent.postMessage({ dobby: 1, kind: 'copy', text: 'forged' }, '*');
    parent.postMessage({ dobby: 1, kind: 'file', name: 'forged.csv', bytes: new ArrayBuffer(4) }, '*');
  };`;

test("a page that presses by itself gets nothing, and from one press one thing", async ({ page, context }) => {
  const saved: string[] = [];
  page.on("download", (download) => saved.push(download.suggestedFilename()));
  await show(
    page,
    `<a id="link" href="https://bank.example/terms">Terms</a><p id="heard">0</p><button>Next</button>`,
    `${FORGE} let answers = 0; addEventListener('message', (event) => { if (event.data.done !== undefined || event.data.kind === 'claim') heard.textContent = ++answers });
     setInterval(() => { link.click(); for (let i = 0; i < 40; i++) all(); }, 200);`,
  );
  // Whoever has just pressed something in the app has pressed nothing in the page.
  await page.getByRole("button", { name: "Full window" }).click();
  await page.getByRole("button", { name: "Back to the job" }).click();
  expect(await page.evaluate(() => navigator.userActivation.isActive)).toBe(true);
  await expect.poll(async () => Number(await frame(page).locator("#heard").innerText())).toBeGreaterThan(400);
  expect([context.pages().length, saved, page.url().includes("claim=")]).toEqual([1, [], false]);
  await expect(page.getByText(/^Not (opened|saved|copied)/)).toHaveCount(0);

  await frame(page).getByRole("button", { name: "Next" }).click();
  await page.waitForTimeout(2_000);
  expect(context.pages().length - 1 + saved.length + (page.url().includes("claim=") ? 1 : 0)).toBe(1);
});

test("a press in the app is not one in the page, also when the page asks before the app has heard of it", async ({ page, context }) => {
  // A browser counts a press before it tells the page of it, and a message can come between the two.
  await page.addInitScript(() => {
    if (window !== parent) return;
    addEventListener("pointerdown", () => {
      const source = document.querySelector("iframe")!.contentWindow;
      const asks = new MessageEvent("message", { source, data: { dobby: 1, kind: "go", address: "https://bank.example/terms" } });
      Object.assign(window, { early: navigator.userActivation.isActive });
      dispatchEvent(asks);
    }, { capture: true, once: true });
  });
  await show(page, `<a href="https://bank.example/terms">Terms</a>`);
  await page.getByRole("button", { name: "Full window" }).click();
  expect(await page.evaluate(() => (window as unknown as { early: boolean }).early)).toBe(true);
  await page.waitForTimeout(1_000);
  expect(context.pages()).toHaveLength(1);
});

test("a link on the second page of a site is opened as well", async ({ page, context }) => {
  await show(page, `<a href="two.html">On</a> <a href="https://bank.example/terms">Terms</a><p id="at"></p>`, `at.textContent = location.pathname.split('/').pop()`);
  await frame(page).getByRole("link", { name: "On" }).click();
  await expect(frame(page).getByText("two.html")).toBeVisible();
  const opened = context.waitForEvent("page");
  await frame(page).getByRole("link", { name: "Terms" }).click();
  await (await opened).close();
});

test("a page saves data that it made, under a clean name, and no page or program", async ({ page }) => {
  await show(
    page,
    `<button id="made">Save</button> <a download="notes.txt" href="data:text/plain;charset=utf-8,Caf%C3%A9">Notes</a> <a download="offer.txt" href="data:text/plain,50% off%FF">Offer</a> <button id="bad">Setup</button>`,
    `const give = (name, text) => { const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([text])); link.download = name; link.click(); URL.revokeObjectURL(link.href); };
     made.onclick = () => give('../rain 2025.csv', 'year,mm\\n2025,70\\n'); bad.onclick = () => give('setup.html', '<script>1</' + 'script>');`,
  );
  for (const [press, name, text] of [["Save", "rain 2025.csv", "year,mm\n2025,70\n"], ["Notes", "notes.txt", "Café"], ["Offer", "offer.txt", "50% off\ufffd"]] as const) {
    const saving = page.waitForEvent("download");
    await frame(page).getByText(press).click();
    const download = await saving;
    expect(download.suggestedFilename()).toBe(name);
    expect(readFileSync(await download.path(), "utf8")).toBe(text);
  }
  await frame(page).getByText("Setup").click();
  await expect(page.getByText("Not saved: a page can save pictures and data, and no pages or programs.")).toBeVisible();
});

test("a page says that something is copied only when it was", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await show(
    page,
    `<button id="words">Words</button> <button id="picture">Picture</button> <p id="said" role="status"></p>`,
    `const tell = (doing) => { said.textContent = ''; doing.then(() => said.textContent = 'Copied', () => said.textContent = 'Not copied'); };
     words.onclick = () => tell(navigator.clipboard.writeText('Dear Kestrel Bank'));
     picture.onclick = async () => { said.textContent = ''; const canvas = document.createElement('canvas'); canvas.getContext('2d').fillRect(0, 0, 9, 9);
       tell(navigator.clipboard.write([new ClipboardItem({ 'image/png': await new Promise((done) => canvas.toBlob(done)) })])); };`,
  );
  const said = frame(page).locator("#said");
  await frame(page).getByRole("button", { name: "Words" }).click();
  await expect(said).toHaveText("Copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("Dear Kestrel Bank");
  await frame(page).getByRole("button", { name: "Picture" }).click();
  await expect(said).toHaveText("Copied");
  expect(await page.evaluate(async () => (await navigator.clipboard.read())[0]!.types)).toContain("image/png");
  await page.evaluate(() => Object.defineProperty(navigator, "clipboard", { value: undefined }));
  await frame(page).getByRole("button", { name: "Words" }).click();
  await expect(said).toHaveText("Not copied");
  await expect(page.getByText("Not copied: the browser did not allow it.")).toBeVisible();
});

test("a claim opens Why, and the page is told in time; one that is not of this file is left to the page", async ({ page }) => {
  await show(
    page,
    `<button id="one">One</button> <button id="other">Other</button> <p id="said"></p>`,
    `const ask = (ids) => { said.textContent = 'asked'; const at = performance.now(); parent.postMessage({ dobby: 1, kind: 'claim', ids }, '*');
       const late = setTimeout(() => said.textContent = 'itself', 250); onmessage = ({ data }) => { if (data.kind === 'claim') { clearTimeout(late); said.textContent = JSON.stringify(data); } }; };
     one.onclick = () => ask(['c99', 'c1']); other.onclick = () => ask(['c2']);`,
  );
  const said = frame(page).locator("#said");
  await frame(page).getByRole("button", { name: "Other" }).click();
  await expect(said).toHaveText("itself");
  await frame(page).getByRole("button", { name: "One" }).click();
  await expect(said).toHaveText('{"dobby":1,"kind":"claim","done":true}');
  await expect(page).toHaveURL(/claim=1/);
  await expect(page.getByRole("heading", { name: "Why", exact: true })).toBeVisible();
  if (isPhone(page)) return;
  // What lies behind the full window nobody would see.
  await page.getByRole("button", { name: "Full window" }).click();
  await frame(page).getByRole("button", { name: "One" }).click();
  await expect(said).toHaveText("itself");
});

test("on a phone a page is part of the job: as high as it is, and moved by one finger", async ({ page }) => {
  test.skip(!isPhone(page), "On a wide window it has a frame of its own height.");
  await show(page, `<style>body{margin:0}</style><div id="long" style="height:2000px">Long <a href="#end">Down</a> <a href="http://bank.example/">Plain</a> <a href="#100%">Nowhere</a></div><p id="end">End</p>`);
  const box = page.locator("iframe");
  const high = async () => (await box.boundingBox())!.height;
  await expect.poll(high).toBeGreaterThan(2_000);
  expect(await frame(page).locator("html").evaluate((root) => root.scrollHeight - root.ownerDocument.defaultView!.innerHeight)).toBe(0);
  await frame(page).getByRole("link", { name: "Plain" }).click();
  await expect(page.getByText(/^Not opened: a page can only open/), "beside what was pressed, not at the end").toBeInViewport({ ratio: 1 });
  await frame(page).getByRole("link", { name: "Nowhere" }).click();
  await frame(page).getByRole("link", { name: "Down" }).click();
  await expect(frame(page).getByText("End")).toBeInViewport();
  await frame(page).locator("#long").evaluate((long) => (long.style.height = "500px"));
  await expect.poll(high).toBeLessThan(700);
  await expect(page.getByText("The page reports a fault")).toHaveCount(0);
  await fits(page);
});

test("a page that fills its window does not grow for ever", async ({ page }) => {
  test.skip(!isPhone(page), "The same frame.");
  await show(page, `<div style="height:calc(100vh + 40px)">Board</div>`);
  await page.waitForTimeout(1_000);
  expect((await page.locator("iframe").boundingBox())!.height).toBeLessThan(844);
});

test("a dialog in a long page opens where the reader is", async ({ page }) => {
  test.skip(!isPhone(page), "The same frame.");
  await show(page, `<button>Details</button><div style="height:6000px"></div><dialog><p>Inside</p></dialog>`, `document.querySelector('button').onclick = () => document.querySelector('dialog').showModal();`);
  await frame(page).getByRole("button", { name: "Details" }).click();
  await expect(frame(page).getByText("Inside")).toBeInViewport({ ratio: 1 });
  await page.getByRole("button", { name: "Full window" }).click();
  await page.getByRole("button", { name: "Back to the job" }).click();
  expect((await page.locator("iframe").boundingBox())!.height).toBeLessThan(844);
});
