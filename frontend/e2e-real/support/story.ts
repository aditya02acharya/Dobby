import type { Locator, Page } from "@playwright/test";
import { expect } from "./test.ts";

// What the scripted model `mock/walkthrough` makes of these two requests is in stack/walkthrough.py.

export const QUESTION = "How many electric buses carry passengers in Velmora?";
export const ANSWER_TITLE = "Electric buses in passenger service";
export const BRIEFING = [
  "Write a one-page briefing on the electric bus programme of Velmora for the transport committee.",
  "Say how many buses carry passengers today.",
  "Keep it under 400 words.",
];
export const BRIEFING_TITLE = "Briefing on Velmora's electric buses";
export const PASSCODE = "a long passcode for tests";

export const line = (page: Page, number: number): Locator => page.getByLabel(`Line ${number} of the brief`);

/** Chooses a model in one of the sentences that have a blank for it. */
export async function chooseModel(page: Page, blank: RegExp, model: string): Promise<void> {
  await page.getByRole("combobox", { name: blank }).click();
  // The list opens with its search line focused.
  await expect(page.getByPlaceholder("Search by name or gateway").and(page.locator(":focus"))).toBeVisible();
  await page.keyboard.type(model);
  await page.getByRole("option", { name: new RegExp(model) }).filter({ visible: true }).first().click();
}

/** Opens a job from the list of past jobs, by its title: the newest one of that name. */
export async function openPastJob(page: Page, title: string): Promise<void> {
  await page.goto("/archive");
  await page.getByRole("link", { name: title }).first().click();
  await expect(page).toHaveURL(/\/jobs\/job_/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

/** The time on this browser's clock as the web app writes it, for a moment that has just passed. */
export function clockNow(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    [Date.now() - 120_000, Date.now() - 60_000, Date.now()].map((at) =>
      new Date(at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }),
    ),
  );
}
