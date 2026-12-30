import { mkdirSync } from "node:fs";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";
import type { Scenario } from "../fixtures/world.ts";
import { open } from "./scene.ts";

// Takes pictures of a page, to look at: npm run shots -- --path /jobs/job_depot --out /tmp/shots
// Needs a running fixture server, such as `npm run dev:fixtures`.

const { values } = parseArgs({
  options: {
    path: { type: "string", default: "/" },
    out: { type: "string", default: "shots" },
    scenario: { type: "string", default: "usual" },
    base: { type: "string", default: "http://127.0.0.1:5173" },
    full: { type: "boolean", default: false },
  },
});

mkdirSync(values.out, { recursive: true });
const name = values.path.replace(/\W+/g, "-").replace(/^-|-$/g, "") || "desk";
const browser = await chromium.launch();
for (const [size, viewport] of Object.entries({ wide: { width: 1440, height: 900 }, phone: { width: 390, height: 844 } })) {
  for (const theme of ["light", "dark"] as const) {
    const context = await browser.newContext({ baseURL: values.base, viewport, timezoneId: "UTC", locale: "en-GB" });
    const page = await context.newPage();
    page.on("console", (message) => message.type() === "error" && console.log(`${size} ${theme}: ${message.text()}`));
    page.on("pageerror", (error) => console.log(`${size} ${theme}: ${error.message}`));
    await open(page, values.path, { scenario: values.scenario as Scenario, theme });
    // The event stream never ends, so waiting for a quiet network would not either.
    await page.waitForTimeout(1_500);
    const file = `${values.out}/${name}-${values.scenario}-${size}-${theme}.png`;
    await page.screenshot({ path: file, fullPage: values.full });
    console.log(file);
    await context.close();
  }
}
await browser.close();
