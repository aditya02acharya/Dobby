import { expect, test } from "@playwright/test";
import type { Scenario } from "../fixtures/world.ts";
import { accessible, fits } from "./checks.ts";
import { open } from "./scene.ts";

// Every address of the app, in both themes: nothing that axe can find, nothing wider than the
// window, one first heading, and nothing in the browser's log.

const DEPOT = "/jobs/job_depot";
const ADDRESSES: readonly (string | [path: string, scenario: Scenario])[] = [
  "/",
  ["/", "decisions"],
  ["/", "quiet"],
  ["/", "broken"],
  "/new",
  "/new?repeat=true",
  ["/start", "first-run"],
  "/archive",
  "/archive?q=nothing-like-this",
  "/standing",
  "/standing?work=sw_ridership",
  "/learning",
  "/learning?part=lessons",
  "/learning?part=prompts",
  "/learning?part=record",
  "/setup",
  "/setup?part=models",
  "/setup?part=limits",
  "/setup?part=people",
  "/setup?part=connections",
  "/setup?part=system",
  DEPOT,
  `${DEPOT}?deliverable=del_workbook`,
  `${DEPOT}?view=pages`,
  `${DEPOT}?compare=5`,
  `${DEPOT}?panel=brief`,
  `${DEPOT}?panel=limits`,
  `${DEPOT}?panel=instruct`,
  `${DEPOT}/replay`,
  "/jobs/job_timetable",
  "/jobs/job_slides",
  "/jobs/job_website",
  "/jobs/job_blocked",
  "/jobs/job_cancelled",
  "/jobs/job_lease",
  "/jobs/job_letters",
  "/jobs/job_letters/approve/act_letter_2",
  "/jobs/job_queued",
  "/jobs/none",
  "/nowhere",
  ["/sign-in", "signed-out"],
];

for (const theme of ["light", "dark"] as const) {
  for (const address of ADDRESSES) {
    const [path, scenario] = typeof address === "string" ? [address, "usual" as const] : address;
    test(`${path}${scenario === "usual" ? "" : ` (${scenario})`} is sound, ${theme}`, async ({ page }) => {
      const said: string[] = [];
      page.on("pageerror", (error) => said.push(error.message));
      page.on("console", (message) => {
        // A browser logs each refused request itself. That a job is gone is what one of these is for.
        if (message.type() === "error" && !message.text().startsWith("Failed to load resource")) said.push(message.text());
      });
      await open(page, path, { theme, scenario });
      await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
      await page.waitForLoadState("load");
      await expect(page.getByRole("status").filter({ hasText: /^(Reading|Opening) / })).toHaveCount(0);
      await fits(page);
      expect(said).toEqual([]);
      await accessible(page); // last, because axe asks for the style sheets of a framed site, which is refused
    });
  }
}
