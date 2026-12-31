import type { Page } from "@playwright/test";
import { expect, test } from "./support/test.ts";

// The system is stack/fleet_register.py, whose booking tool changes once it has been asked again.

const tool = (page: Page, name: string) => page.getByRole("listitem").filter({ has: page.getByRole("heading", { name }) });

test("a system is connected, and a tool of it is used only after somebody has read it", async ({ page }) => {
  await page.goto("/setup?part=connections");
  await page.getByRole("button", { name: "Connect a system" }).click();
  const form = page.getByRole("dialog", { name: "Connect a system" });
  await form.getByLabel("Name").fill("Fleet register");
  await form.getByLabel("Address").fill("http://fleet-register:9100/mcp");
  await form.getByRole("button", { name: "Connect it" }).click();
  await expect(form).toBeHidden();

  await expect(page.getByRole("heading", { name: "Waiting for you to read them" })).toBeVisible();
  await expect(tool(page, "bus_status")).toContainText("The server says this only reads. Nobody has checked this.");
  await expect(tool(page, "bus_status")).toContainText("Fleet number, such as 4107");
  const sent = page.waitForRequest((request) => request.method() === "PATCH");
  await tool(page, "book_repair").getByRole("button", { name: "Let Dobby use it" }).click();
  expect((await sent).postDataJSON()).toMatchObject({ accepted: true, definition_hash: expect.stringMatching(/^[0-9a-f]{64}$/) });
  await expect(tool(page, "book_repair").getByRole("button", { name: "Stop using it" })).toBeVisible();
});

test("a tool that changed is held back until somebody has read what is new", async ({ page }) => {
  await page.goto("/setup?part=connections");
  await page.getByRole("button", { name: "Ask it again" }).click();
  await expect(page.getByRole("heading", { name: "Changed since it was accepted, so Dobby stopped using it" })).toBeVisible();
  await expect(tool(page, "book_repair").locator("ins").first()).toContainText("tells its depot by text message");

  // The desk asks for the same decision.
  await page.goto("/");
  await page.getByRole("link", { name: "Compare the two" }).click();
  await expect(page).toHaveURL(/part=connections/);
  await tool(page, "book_repair").getByRole("button", { name: "Accept this new version" }).click();
  await expect(tool(page, "book_repair").getByRole("button", { name: "Stop using it" })).toBeVisible();

  await page.getByRole("button", { name: "Disconnect Fleet register" }).click();
  await page.getByRole("button", { name: "Disconnect it" }).click();
  await expect(page.getByRole("heading", { name: "Nothing is connected" })).toBeVisible();
});
