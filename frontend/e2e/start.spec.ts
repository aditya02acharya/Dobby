import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";
import { accessible, fits } from "./checks.ts";
import { paste } from "./paste.ts";
import { open } from "./scene.ts";

const connect = async (page: Page) => {
  await page.getByRole("button", { name: /^(Connect to OpenRouter and test it|Save and test it)$/ }).click();
};

for (const theme of ["light", "dark"] as const) {
  test(`the first page is accessible and fits, ${theme}`, async ({ page }) => {
    await open(page, "/", { scenario: "first-run", theme });
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Connect a model to work with");
    await accessible(page);
    await fits(page);
    await paste(page, "sk-or-v1-right");
    await accessible(page);
    await fits(page);
    await connect(page);
    await expect(page.getByRole("heading", { name: "OpenRouter is connected" })).toBeFocused();
    await accessible(page);
    await fits(page);
  });
}

test("a service, a key and a model open the desk, also after a wrong key", async ({ page }) => {
  await open(page, "/", { scenario: "first-run" });
  await page.getByRole("button", { name: "Choose a service from the list" }).click();
  await page.getByRole("radio", { name: "OpenRouter" }).check();
  await connect(page);
  await expect(page.getByText("Paste the key that OpenRouter gave you.")).toBeVisible();
  await page.getByLabel("OpenRouter key").fill("sk-or-v1-wrong");
  await connect(page);
  await expect(page.getByRole("alert")).toHaveText(/did not accept the key/);
  await expect(page.getByLabel("OpenRouter key")).toHaveValue("");
  const corrected = page.waitForRequest((request) => request.method() === "PUT" && request.url().includes("/api/gateways/"));
  await page.getByLabel("OpenRouter key").fill("sk-or-v1-right");
  await connect(page);
  await corrected; // the same one is corrected, not a second one added
  await page.getByRole("combobox", { name: /does the work/ }).click();
  await page.getByRole("option", { name: /Heron Large/ }).first().click();
  await page.getByRole("button", { name: "Use this model and open the desk" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
  await expect(page.getByText("Demonstration.", { exact: true })).toBeHidden();
});

test("two services stand side by side, one for the work and one to judge it", async ({ page }) => {
  await open(page, "/", { scenario: "first-run" });
  await paste(page, "sk-or-v1-first");
  await connect(page);
  await page.getByRole("button", { name: "Connect another service beside it" }).click();
  await paste(page, "sk-ant-api03-second");
  await page.getByRole("radio", { name: /^No, not under my agreement/ }).check();
  await page.getByRole("button", { name: "Connect to Anthropic and test it" }).click();
  await expect(page.getByRole("heading", { name: "OpenRouter is connected" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Anthropic is connected" })).toBeFocused();

  await page.getByRole("combobox", { name: /does the work/ }).click();
  await page.getByRole("group", { name: /^Anthropic/ }).getByRole("option", { name: /Heron Large/ }).click();
  await page.getByRole("button", { name: "Try it with a tiny question first" }).click();
  await expect(page.getByText("It used a tool when it was asked to.")).toBeVisible();
  await page.getByRole("combobox", { name: /judges the evidence/ }).click();
  await page.getByRole("group", { name: /^OpenRouter/ }).getByRole("option", { name: /Quarry 2/ }).click();
  await accessible(page);
  await fits(page);
  const saved = page.waitForRequest((request) => request.method() === "PUT" && request.url().endsWith("/api/settings"));
  await page.getByRole("button", { name: "Use this model and open the desk" }).click();
  const { default_model, review_model } = (await saved).postDataJSON() as Record<string, string>;
  expect(default_model?.split("/")[0]).not.toBe(review_model?.split("/")[0]);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
});

test("a service that does not list its models asks for their names", async ({ page }) => {
  await open(page, "/", { scenario: "first-run" });
  await paste(page, "https://calder.openai.azure.com/ 0123456789abcdef0123456789abcdef");
  await page.getByRole("radio", { name: /^No, not under my agreement/ }).check();
  await page.getByRole("button", { name: /^Connect to Azure/ }).click();
  await page.getByLabel("Name of the deployment").fill("our-gpt");
  await page.getByRole("button", { name: "Add it and try it" }).click();
  await expect(page.getByText("our-gpt answered a small question.")).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Model that does the work: our-gpt" })).toBeVisible();
  await page.getByRole("button", { name: "Use this model and open the desk" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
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
