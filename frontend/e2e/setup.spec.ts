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

test("an owner says whether a model may make pages, and sees why Dobby did not trust it with them", async ({ page }) => {
  await open(page, "/setup?part=models&q=plover");
  await page.getByRole("main").getByRole("button", { name: "Plover", exact: true }).click();
  await page.getByText("If it does not work well").click();
  await expect(page.getByText(/Dobby cannot tell that this one is large/)).toBeVisible();
  const sent = page.waitForRequest((request) => request.method() === "PATCH");
  await page.getByLabel("What it may make").selectOption("pages and drawings as well");
  expect((await sent).postDataJSON()).toEqual({ makes_pages: true });
  await expect(page.getByText(/An owner chose this\./)).toBeVisible();
  await accessible(page);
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

test("making somebody a viewer says what it stops", async ({ page }) => {
  await open(page, "/setup?part=people");
  await page.getByRole("button", { name: "Change Tom Braddock" }).click();
  const form = page.getByRole("dialog");
  const said = form.getByText("Saving this stops their unfinished jobs and pauses their standing work.");
  await expect(said).toHaveCount(0);
  await form.getByRole("radio", { name: /Viewer/ }).check();
  await expect(said).toBeVisible();
});

test("a tool that changed is held back until somebody has read the change", async ({ page }) => {
  await open(page, "/setup?part=connections");
  const changed = page.getByRole("listitem").filter({ hasText: "book_repair" });
  await expect(page.getByRole("heading", { name: "Changed since it was accepted, so Dobby stopped using it" })).toBeVisible();
  // What is new is said once, where it is compared.
  await expect(changed.getByText(/Books a repair slot/).filter({ visible: true })).toHaveCount(1);
  await expect(changed.getByText("Fleet number").filter({ visible: true })).toHaveCount(0);
  await expect(changed.locator("ins").first()).toContainText("and tells everyone in notify");
  await changed.getByRole("button", { name: /Accept this new version/ }).click();
  await expect(page.getByRole("button", { name: /Accept this new version/ })).toHaveCount(0);

  const waiting = page.getByRole("listitem").filter({ hasText: "retire_vehicle" });
  await waiting.getByRole("button", { name: /Let Dobby use it/ }).click();
  await expect(waiting.getByRole("button", { name: "Stop using it: retire_vehicle" })).toBeVisible();
});

test("health says what has stopped and what that means", async ({ page }) => {
  await open(page, "/setup?part=system", { scenario: "broken" });
  await expect(page.getByText("Two parts have stopped: the worker and the sandbox.")).toBeVisible();
  await expect(page.getByText("Jobs wait until it is back.")).toBeVisible();
  await expect(page.getByRole("link", { name: "See what is wrong" })).toHaveCount(0);
  await accessible(page);
});

test("somebody who is not an owner can read the setup and change nothing", async ({ page }) => {
  await open(page, "/setup", { scenario: "viewer" });
  await expect(page.getByText("You can read this. Only an owner can change it.")).toBeVisible();
  await expect(page.getByRole("main").getByRole("button")).toHaveCount(0);
  for (const part of ["people", "connections"]) {
    await open(page, `/setup?part=${part}`, { scenario: "viewer" });
    await expect(page.getByRole("main").getByRole("heading", { level: 2 }).first()).toBeVisible();
    await expect(page.getByRole("main").getByRole("button", { name: /^(Add|Connect|Change|Remove|Disconnect|Ask|Accept|Let|Stop)/ })).toHaveCount(0);
  }
  await open(page, "/setup?part=limits", { scenario: "viewer" });
  await expect(page.getByRole("textbox", { name: /Most that one job/ })).toBeDisabled();
});

test("with nothing set up, it leads to the first gateway", async ({ page }) => {
  await open(page, "/setup?part=models", { scenario: "first-run" });
  await page.getByRole("link", { name: "add one" }).click();
  await expect(page.getByRole("button", { name: "Add a gateway" })).toBeVisible();
  await accessible(page);
});

test("everybody finds what later jobs go by from the setup", async ({ page }) => {
  await open(page, "/setup", { scenario: "viewer" });
  await page.getByRole("navigation", { name: "Parts of the setup" }).getByRole("link", { name: "Kept for later jobs" }).click();
  await expect(page.getByRole("region", { name: "Everybody’s" })).toBeVisible();
});

test("a gateway is tested again and removed where it is changed", async ({ page }) => {
  await open(page, "/setup");
  await page.getByRole("button", { name: "Change House gateway" }).click();
  await expect(page.getByRole("dialog")).toContainText("key ends in x4Kd");
  await accessible(page);
  await page.getByRole("button", { name: "Remove this gateway" }).click();
  await page.getByRole("button", { name: "Remove it and its key" }).click();
  await expect(page.getByRole("heading", { name: "House gateway" })).toHaveCount(0);
});

test("the demonstration can be removed", async ({ page }) => {
  await open(page, "/setup", { scenario: "demo" });
  await expect(page.getByRole("button", { name: "Remove Demonstration" })).toBeVisible();
});

test("models that are in use or were tested come first, and the rest when asked", async ({ page }) => {
  await open(page, "/setup?part=models");
  const rows = page.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(6);
  await expect(page.getByRole("row", { name: /Harrier 9B/ })).toContainText("Cannot use tools");
  await page.getByRole("button", { name: /^Show all \d+ models$/ }).click();
  await expect(page.getByRole("row", { name: /Avocet 1 Small/ })).toBeVisible();
});

test("reading and drafting are only listed when somebody wants to limit them", async ({ page }) => {
  await open(page, "/setup?part=limits");
  await expect(page.getByText("($18.42 today)")).toBeVisible();
  const drafting = page.getByRole("row", { name: /^Draft/ });
  await expect(drafting).toHaveCount(0);
  await page.getByRole("button", { name: "Limit reading and drafting too" }).click();
  await expect(drafting).toBeVisible();
});

test("health is one line when nothing is wrong, and speaks of what is", async ({ page }) => {
  await open(page, "/setup?part=system");
  await expect(page.getByRole("heading", { name: "Every part is working, but searching the web has trouble." })).toBeVisible();
  await expect(page.getByText("Two of three search engines refuse requests today.")).toBeVisible();
  await expect(page.getByText("Reduced: programs are held by the container alone.")).toBeVisible();
  await expect(page.getByRole("main").getByText("Database")).toHaveCount(0);
  await expect(page.getByText(/BRAVE_API_KEY/)).toBeHidden();
  await page.getByText("Other ways to search the web").click();
  await expect(page.getByText(/BRAVE_API_KEY/)).toBeVisible();
});
