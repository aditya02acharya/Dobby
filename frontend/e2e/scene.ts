import type { Page } from "@playwright/test";
import { STORY_NOW } from "../fixtures/clock.ts";
import type { Scenario } from "../fixtures/world.ts";

export interface Scene {
  scenario?: Scenario;
  theme?: "light" | "dark";
}

/** Opens a page in a world of its own, at the moment of the fixtures' story. */
export async function open(page: Page, path: string, { scenario = "usual", theme = "light" }: Scene = {}): Promise<void> {
  await page.clock.setFixedTime(STORY_NOW);
  await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
  await page.goto(`/__scenario/${scenario}?clock=fixed&to=${encodeURIComponent(path)}`);
}
