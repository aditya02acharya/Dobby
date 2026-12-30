import { chooseModel } from "./support/story.ts";
import { expect, test } from "./support/test.ts";

test("a new installation leads to the demonstration, and from there to the desk", async ({ page }) => {
  await page.goto("/");
  const desk = page.getByRole("heading", { level: 1, name: /needs you|need you/ });
  const start = page.getByRole("heading", { level: 1, name: "Connect a model to work with" });
  await expect(desk.or(start)).toBeVisible();
  test.skip(await desk.isVisible(), "This stack has been set up before");

  await expect(page).toHaveURL(/\/start$/);
  await expect(page.getByText("No model runs in it.")).toBeVisible();
  await page.getByRole("button", { name: "Try the demonstration" }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("The answers come from a script, not from a model.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Nothing needs you.");
});

test("the models for the work, the judging and the sorting are chosen in the setup", async ({ page }) => {
  await page.goto("/setup");
  await expect(page.getByRole("listitem").filter({ hasText: "http://mock-gateway:9000/v1" })).toContainText("The answers are written in advance");

  await page.getByRole("navigation", { name: "Parts of the setup" }).getByRole("link", { name: "Models" }).click();
  await chooseModel(page, /^Model that does the work/, "Mock: Walkthrough");
  await expect(page.getByRole("combobox", { name: "Model that does the work: Mock: Walkthrough" })).toBeVisible();
  await chooseModel(page, /^Model that judges the evidence/, "Mock: Walkthrough");
  await chooseModel(page, /^Model that sorts/, "Mock: Walkthrough");
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Model that does the work: Mock: Walkthrough" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Model that judges the evidence: Mock: Walkthrough" })).toBeVisible();

  await page.getByRole("searchbox", { name: "Search models" }).fill("walkthrough");
  await expect(page.getByRole("row", { name: /Mock: Walkthrough/ })).toContainText("$1.00");
});

test("every part of the system reports that it works", async ({ page }) => {
  await page.goto("/setup?part=system");
  for (const part of ["Database", "Worker", "Gateways", "Sandbox"]) {
    await expect(page.getByRole("main").getByText(part, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByRole("main")).not.toContainText(/stopped|not running|does not answer/i);
});
