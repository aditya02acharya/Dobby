import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits } from "./checks.ts";
import { open } from "./scene.ts";

const connect = async (page: Page, key: string) => {
  await page.getByRole("textbox", { name: "Key" }).fill(key);
  await page.getByRole("button", { name: /^(Connect and test it|Test it again)$/ }).click();
};

for (const theme of ["light", "dark"] as const) {
  test(`the first page is accessible and fits, ${theme}`, async ({ page }) => {
    await open(page, "/", { scenario: "first-run", theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Connect a model to work with");
    await accessible(page);
    await fits(page);
    await connect(page, "sk-right");
    await expect(page.getByRole("heading", { name: "OpenRouter is connected" })).toBeFocused();
    await accessible(page);
    await fits(page);
  });
}

test("a service, a key and a model open the desk, also after a wrong key", async ({ page }) => {
  await open(page, "/", { scenario: "first-run" });
  await connect(page, "");
  await expect(page.getByText("Paste the key that this service gave you.")).toBeVisible();
  await connect(page, "sk-wrong");
  await expect(page.getByRole("alert")).toHaveText(/refused this key/);
  const corrected = page.waitForRequest((request) => request.method() === "PUT" && request.url().includes("/api/gateways/"));
  await connect(page, "sk-right");
  await corrected; // the same one is corrected, not a second one added
  await page.getByRole("combobox", { name: /does the work/ }).click();
  await page.getByRole("option", { name: /Heron Large/ }).first().click();
  await page.getByRole("button", { name: "Use this model and open the desk" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
  await expect(page.getByText("Demonstration.", { exact: true })).toBeHidden();
});

test("the demonstration says what it is before and after it starts", async ({ page }) => {
  await open(page, "/start", { scenario: "first-run" });
  await expect(page.getByText("No model runs in it.")).toBeVisible();
  await page.getByRole("button", { name: "Try the demonstration" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("The answers come from a script, not from a model.")).toBeVisible();
});

test("once a model is connected, there is nothing to set up here", async ({ page }) => {
  await open(page, "/start");
  await expect(page).toHaveURL(/\/$/);
});
