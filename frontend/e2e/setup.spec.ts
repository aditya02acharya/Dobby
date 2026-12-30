import { expect, test } from "@playwright/test";
import { accessible, fits, isPhone } from "./checks.ts";
import { open } from "./scene.ts";

const PARTS = ["gateways", "models", "limits", "people", "connections", "system"] as const;

for (const theme of ["light", "dark"] as const) {
  test(`every part of the setup is accessible and fits, ${theme}`, async ({ page }) => {
    for (const part of PARTS) {
      await open(page, `/setup?part=${part}`, { theme });
      await expect(page.getByRole("main").getByRole("heading", { level: 2 }).first()).toBeVisible();
      await expect(page.getByRole("navigation", { name: "Parts of the setup" }).locator("[aria-current=page]")).toBeInViewport();
      await fits(page);
      await accessible(page);
    }
  });
}

test("a gateway says why it does not work, and what to do", async ({ page }) => {
  await open(page, "/setup");
  await expect(page.getByText("AgentRouter admits only programs it has approved, and it refused Dobby.")).toBeVisible();
  await expect(page.getByText("use http://host.docker.internal:11434/v1")).toBeVisible();
});

test("a key is asked for, sent once, and never shown again", async ({ page }) => {
  await open(page, "/setup");
  await page.getByRole("button", { name: "Add a gateway" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Service").selectOption("agentrouter");
  await expect(form.getByText("Dobby does not pretend to be another program.")).toBeVisible();
  await form.getByRole("button", { name: "Add it and test it" }).click();
  await expect(form.getByText("This gateway needs a key.")).toBeVisible();
  await accessible(page);

  await form.getByLabel("Service").selectOption("vercel");
  await form.getByLabel("Key", { exact: true }).fill("a-made-up-key-9z8y");
  await form.getByRole("button", { name: "Add it and test it" }).click();
  await expect(form).toBeHidden();
  const added = page.getByRole("listitem").filter({ hasText: "Vercel AI Gateway" });
  await expect(added.getByText("Key ends in 9z8y")).toBeVisible();
  await expect(page.getByText("a-made-up-key")).toHaveCount(0);
});

test("a key does not follow a gateway to another address", async ({ page }) => {
  await open(page, "/setup");
  await page.getByRole("button", { name: "Change House gateway" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Address").fill("https://elsewhere.example/v1");
  await form.getByRole("button", { name: "Save and test it" }).click();
  await expect(form.getByText("Enter the key again, because the address is a different one.")).toBeVisible();
});

test("what the gateway says and what the test found stand side by side", async ({ page }) => {
  await open(page, "/setup?part=models");
  await page.getByRole("searchbox", { name: "Search models" }).fill("wren mini");
  await page.getByRole("main").getByRole("button", { name: "Wren Mini", exact: true }).click();
  const images = page.getByRole("row", { name: /Sees images/ });
  await expect(images.getByRole("cell")).toHaveText(["Yes", "No"]);
  await expect(page.getByText("It is said to see images, but its gateway refuses them.")).toBeVisible();
  if (isPhone(page)) await accessible(page);
});

test("a model without a price gets one, and says who set it", async ({ page }) => {
  await open(page, "/setup?part=models&q=harrier");
  await page.getByRole("main").getByRole("button", { name: "Harrier 9B", exact: true }).click();
  await page.getByLabel(/^In$/).fill("0.20");
  await page.getByLabel(/^Out$/).fill("0.60");
  await page.getByRole("button", { name: /^Save/ }).click();
  await expect(page.getByText("$0.20 in, $0.60 out, for a million tokens.")).toBeVisible();
});

test("limits are changed in their sentence, and hold the defaults to them", async ({ page }) => {
  await open(page, "/setup?part=limits");
  const most = page.getByRole("textbox", { name: /Most that one job/ });
  await most.fill("lots");
  await most.press("Enter");
  await expect(page.getByText("Write an amount, such as 12.00.")).toBeVisible();
  await most.fill("30");
  await most.press("Enter");
  await expect(most).toHaveValue("$30.00");

  await page.getByRole("button", { name: /never read/ }).click();
  await page.getByRole("textbox", { name: "Sites that jobs may never read" }).fill("https://www.rival.example/prices");
  await page.getByRole("button", { name: "Save the list" }).click();
  await expect(page.getByRole("button", { name: /never read: rival\.example/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: /never read: rival\.example/ })).toBeVisible();
});

test("the last owner stays, and a passcode is never shown", async ({ page }) => {
  await open(page, "/setup?part=people");
  await page.getByRole("button", { name: "Remove Mara Lindqvist" }).click();
  await page.getByRole("button", { name: "Remove this person" }).click();
  await expect(page.getByRole("alert")).toHaveText(/Somebody has to be the owner/);
  await page.getByRole("button", { name: "Keep them" }).click();

  await page.getByRole("button", { name: "Add a person" }).click();
  const form = page.getByRole("dialog");
  await form.getByRole("textbox", { name: "Name" }).fill("Ola Nyberg");
  await form.getByRole("radio", { name: /Approver/ }).check();
  await form.getByLabel("Passcode").fill("four small birds");
  await form.getByRole("button", { name: "Add this person" }).click();
  await expect(page.getByRole("row", { name: /Ola Nyberg/ })).toContainText("Approver");
  await expect(page.getByText("four small birds")).toHaveCount(0);
});

test("somebody who leaves hands their unfinished work over", async ({ page }) => {
  await open(page, "/setup?part=people");
  await page.getByRole("button", { name: "Remove Tom Braddock" }).click();
  const heir = page.getByLabel("Who takes over their unfinished jobs and standing work?");
  // Ruth Okonedo can only read jobs.
  await expect(heir.getByRole("option")).toHaveText(["Mara Lindqvist (you)", /^Nobody\./]);
  if (isPhone(page)) await accessible(page);
  const sent = page.waitForRequest((request) => request.method() === "DELETE");
  await page.getByRole("button", { name: "Remove this person" }).click();
  expect(new URL((await sent).url()).searchParams.get("successor")).toBe("pe_mara");
  await expect(page.getByRole("row", { name: /Tom Braddock/ })).toHaveCount(0);
});

test("a tool that changed is held back until somebody has read the change", async ({ page }) => {
  await open(page, "/setup?part=connections");
  const changed = page.getByRole("listitem").filter({ hasText: "book_repair" });
  await expect(changed.getByText("It changed since it was accepted, so Dobby stopped using it.")).toBeVisible();
  await expect(changed.locator("ins").first()).toContainText("and tells everyone in notify");
  await changed.getByRole("button", { name: /Accept this new version/ }).click();
  await expect(page.getByRole("button", { name: /Accept this new version/ })).toHaveCount(0);

  const waiting = page.getByRole("listitem").filter({ hasText: "retire_vehicle" });
  await waiting.getByRole("button", { name: /Let Dobby use it/ }).click();
  await expect(waiting.getByRole("button", { name: /Stop using it/ })).toBeVisible();
});

test("health says what has stopped and what that means", async ({ page }) => {
  await open(page, "/setup?part=system", { scenario: "broken" });
  await expect(page.getByText("Two parts have stopped: the worker and the sandbox.")).toBeVisible();
  await expect(page.getByText("Jobs wait until it is back.")).toBeVisible();
  await accessible(page);
});

test("somebody who is not an owner can read the setup and change nothing", async ({ page }) => {
  await open(page, "/setup", { scenario: "viewer" });
  await expect(page.getByText("You can read this. Only an owner can change it.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a gateway" })).toBeDisabled();
  await open(page, "/setup?part=limits", { scenario: "viewer" });
  await expect(page.getByRole("textbox", { name: /Most that one job/ })).toBeDisabled();
});

test("with nothing set up, it leads to the first gateway", async ({ page }) => {
  await open(page, "/setup?part=models", { scenario: "first-run" });
  await page.getByRole("link", { name: "add one" }).click();
  await expect(page.getByRole("button", { name: "Add a gateway" })).toBeVisible();
  await accessible(page);
});
