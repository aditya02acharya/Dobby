import type { Page } from "@playwright/test";
import { test as base } from "@playwright/test";
import { STORY_NOW } from "../fixtures/clock.ts";
import type { Scenario } from "../fixtures/world.ts";

/** A test that changes an answer of the server on its way. The page may ask once more just as the test ends, and that must not count. */
export const test = base.extend({
  page: async ({ page }, run) => {
    await run(page);
    await page.unrouteAll({ behavior: "ignoreErrors" });
  },
});

export interface Scene {
  scenario?: Scenario;
  theme?: "light" | "dark";
  /** Lets things move, for a test of what stands where once they have. */
  moving?: boolean;
}

/** Opens a page in a world of its own, at the moment of the fixtures' story. */
export async function open(page: Page, path: string, { scenario = "usual", theme = "light", moving = false }: Scene = {}): Promise<void> {
  await page.clock.setFixedTime(STORY_NOW);
  await page.emulateMedia({ colorScheme: theme, reducedMotion: moving ? "no-preference" : "reduce" });
  await page.goto(`/__scenario/${scenario}?clock=fixed&to=${encodeURIComponent(path)}`);
}
