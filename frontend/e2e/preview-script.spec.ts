import { readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { readMessage } from "../src/lib/pointing.ts";

// The script that the server puts into a page before the app shows it, in a frame like the app's.
const SCRIPT = readFileSync(new URL("../../backend/dobby/deliverables/preview.js", import.meta.url), "utf8");
const LESSON = `<!doctype html><script>${SCRIPT}</script><title>Lesson</title>
  <form data-question="q1"><legend>What is half of 60?</legend>
  <label><input type="radio" name="a" value="30">30</label><label><input type="radio" name="a">50</label>
  <button type="button" onclick="out.textContent = 'Not yet'">Check</button></form><output id="out"></output>
  <button id="save" onclick="localStorage.n = 4; localStorage.setItem('m', 5); document.cookie = 'k=v'; out.textContent = [localStorage.n, localStorage.getItem('m'), localStorage.length, document.cookie]">Save</button>
  <button id="break" onclick="nope()">Break</button>`;

async function show(page: Page, html = LESSON) {
  await page.setContent(`<iframe sandbox="allow-scripts allow-forms allow-modals" style="width:380px;height:500px"></iframe>`);
  await page.evaluate((srcdoc) => {
    const said: unknown[] = [];
    Object.assign(window, { said });
    addEventListener("message", (event) => said.push(event.data));
    document.querySelector("iframe")!.srcdoc = srcdoc;
  }, html);
  const frame = page.frameLocator("iframe");
  await frame.getByRole("button", { name: "Check" }).waitFor();
  /** Without what it tells of itself: that it is there, each press, and how high it is. */
  const said = () => page.evaluate(() => (window as unknown as { said: { kind: string }[] }).said.filter(({ kind }) => !["opened", "pressed", "height"].includes(kind)));
  const tell = (on: boolean, pins: string[] = []) =>
    page.evaluate(
      ([wanted, marks]) => document.querySelector("iframe")!.contentWindow!.postMessage({ dobby: 1, kind: "point", on: wanted, pins: marks }, "*"),
      [on, pins] as const,
    );
  return { frame, said, tell };
}

test("a page that keeps something works where nothing can be kept", async ({ page }) => {
  const { frame, said } = await show(page);
  await frame.getByRole("button", { name: "Save" }).click();
  await expect(frame.locator("#out")).toHaveText("4,5,2,k=v");
  expect(await said()).toEqual([]);
});

test("pointing names the part and what was done before, and presses nothing", async ({ page }) => {
  const { frame, said, tell } = await show(page);
  await frame.getByLabel("50").check();
  await frame.getByRole("button", { name: "Check" }).click();
  await tell(true);
  await expect(frame.locator("dobby-pins")).toBeAttached();
  const box = (await frame.getByRole("button", { name: "Save" }).boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect.poll(async () => (await said()).length).toBe(1);
  await expect(frame.locator("#out")).toHaveText("Not yet");
  expect(readMessage((await said())[0])).toEqual({
    kind: "pointed",
    place: { kind: "element", selector: "#save", words: "the “Save” button", steps: ["Chose “50”", "Pressed “Check”"] },
  });
});

test("a pointed part keeps its mark until it is taken away", async ({ page }) => {
  const { frame, tell } = await show(page);
  await tell(false, ["#save", "#save > nothing"]);
  const mark = frame.locator("dobby-pins [data-pin]");
  await expect(mark).toHaveCount(1);
  await frame.getByRole("button", { name: "Save" }).click(); // the mark is not in the way
  await expect(frame.locator("#out")).toHaveText(/^4/);
  await tell(false);
  await expect(mark).toHaveCount(0);
});

test("the mark does not come along to paper", async ({ page }) => {
  const { frame, tell } = await show(page);
  await tell(false, ["#save"]);
  const layer = frame.locator("dobby-pins");
  await expect(layer).toBeAttached();
  const printed = await frame.locator("html").evaluate((html) => {
    dispatchEvent(new Event("beforeprint"));
    return html.querySelector("dobby-pins");
  });
  expect(printed).toBeNull();
  await expect(layer, "and is back on the page").toBeAttached();
});

test("a fault and the Escape key reach the app, and a dialog keeps its own Escape", async ({ page }) => {
  const { frame, said } = await show(page);
  await frame.getByRole("button", { name: "Break" }).click();
  await expect.poll(async () => (await said()).length).toBe(1);
  expect(readMessage((await said())[0])).toMatchObject({ kind: "failed", text: expect.stringContaining("nope is not defined") });
  await page.keyboard.press("Escape");
  await expect.poll(async () => (await said()).length).toBe(2);
  expect(readMessage((await said())[1])).toEqual({ kind: "escape" });
  await frame.locator("body").evaluate((body) => {
    const dialog = document.createElement("dialog");
    body.append(dialog);
    dialog.showModal();
  });
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  expect(await said()).toHaveLength(2);
});
