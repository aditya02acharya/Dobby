import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const line = (page: Page, number: number) => page.getByLabel(`Line ${number} of the brief`);

for (const theme of ["light", "dark"] as const) {
  test(`the sheet and its list of models are accessible and fit, ${theme}`, async ({ page }) => {
    await open(page, "/new", { theme });
    await expect(line(page, 1)).toBeVisible();
    await accessible(page);
    await fits(page);
    await page.getByRole("button", { name: "Change", exact: true }).click();
    await page.getByRole("combobox", { name: /does the work/ }).click();
    await expect(page.getByRole("option", { name: /Quarry 2/ })).toBeVisible();
    await accessible(page);
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Start later, or repeat" }).click();
    await expect(page.getByRole("heading", { name: "When it runs" })).toBeVisible();
    await accessible(page);
    await fits(page);
  });
}

test("one requirement to a line, written with the keyboard alone", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).focus();
  await page.keyboard.type("A paper on charging");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Ten pages at most");
  await expect(line(page, 2)).toHaveValue("Ten pages at most");
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/jobs"));
  await page.keyboard.press("Control+Enter");
  expect((await sent).postDataJSON()).toMatchObject({ request: "A paper on charging\nTen pages at most", limits: null });
  await expect(page).toHaveURL(/\/jobs\/job_/);
});

test("nothing is started from a blank sheet", async ({ page }) => {
  await open(page, "/new");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page).toHaveURL(/\/new$/);
  await expect(line(page, 1)).toBeFocused();
});

test("what was written is still there after reloading, and on the desk", async ({ page }) => {
  await open(page, "/new");
  await line(page, 1).fill("Do not lose this");
  await page.reload();
  await expect(line(page, 1)).toHaveValue("Do not lose this");
  await page.goto("/");
  await expect(line(page, 1)).toHaveValue("Do not lose this");
});

test("files come along with the request", async ({ page }) => {
  await open(page, "/new");
  await page.getByLabel("Add files").setInputFiles({ name: "rota.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2") });
  await expect(page.getByText("rota.csv")).toBeVisible();
  await line(page, 1).fill("Tidy the rota");
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/jobs"));
  await page.getByRole("button", { name: "Start", exact: true }).click();
  expect(((await sent).postDataJSON() as { materials: unknown[] }).materials).toHaveLength(1);
});

test("a file that is taken away again does not stay on the server", async ({ page }) => {
  await open(page, "/new");
  await page.getByLabel("Add files").setInputFiles({ name: "rota.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2") });
  const deleted = page.waitForRequest((request) => request.method() === "DELETE" && /\/api\/files\/[^/]+$/.test(request.url()));
  if (isPhone(page)) await page.getByRole("button", { name: "A, rota.csv", exact: true }).click();
  await page.getByRole("button", { name: "Remove A, rota.csv" }).click();
  await deleted;
  await expect(page.getByText("rota.csv")).toBeHidden();
});

test("a model is found by name, and one without a price cannot be chosen", async ({ page }) => {
  await open(page, "/new");
  await page.getByRole("button", { name: "Change", exact: true }).click();
  await page.getByRole("combobox", { name: /does the work/ }).click();
  await expect(page.getByRole("option", { name: /Harrier 9B/ })).toHaveAttribute("aria-disabled", "true");
  await page.getByLabel("Search models").fill("wren");
  await page.getByRole("option", { name: /Wren Mini/ }).first().click();
  await expect(page.getByRole("combobox", { name: "Model that does the work: Wren Mini" })).toBeVisible();
});

test("work that repeats is described in words and saved as a schedule", async ({ page }) => {
  await open(page, "/new?repeat=true");
  await line(page, 1).fill("Watch the tariff");
  await expect(page.getByText("The next runs")).toBeVisible();
  const sent = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/standing"));
  await page.getByRole("button", { name: "Set up this work" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ title: "Watch the tariff", trigger: { kind: "cron", cron: "0 9 * * 1-5" }, notify: "on_change" });
  await expect(page).toHaveURL(/\/standing/);
  await expect(page.getByRole("heading", { name: "Watch the tariff" }).first()).toBeVisible();
});

test("a drop on the sheet adds the file", async ({ page }) => {
  test.skip(isPhone(page), "Nothing is dropped on a phone");
  await open(page, "/new");
  const data = await page.evaluateHandle(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(["hello"], "note.txt", { type: "text/plain" }));
    return transfer;
  });
  const sheet = page.getByText("or paste or drop anything here");
  await sheet.dispatchEvent("dragenter", { dataTransfer: data });
  await sheet.dispatchEvent("drop", { dataTransfer: data });
  await expect(page.getByText("note.txt")).toBeVisible();
});
