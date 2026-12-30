import { defineConfig } from "@playwright/test";

// The web app in front of a real stack: the API, the worker, the sandbox and a scripted model.
// Nothing is started here. See "Against a real stack" in the README.

const baseURL = process.env["DOBBY_URL"];
if (!baseURL) throw new Error("Set DOBBY_URL to the address of a running stack, such as http://127.0.0.1:8080.");

const desktop = { width: 1440, height: 900 };

export default defineConfig({
  testDir: ".",
  outputDir: "../test-results/real",
  // One person's day, in order: every file builds on what the one before it left behind.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env["CI"]),
  reporter: "list",
  // A job takes as long as its checks, and the machine may be busy.
  timeout: 300_000,
  expect: { timeout: 45_000 },
  use: {
    baseURL,
    locale: "en-GB",
    // Not the server's zone, and not a whole hour from it, so that a time shown in the wrong zone is seen.
    timezoneId: "Asia/Kolkata",
    viewport: desktop,
    actionTimeout: 45_000,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "day", testMatch: /\d\d-[\w-]+\.spec\.ts$/ },
    { name: "look", testMatch: /look\.spec\.ts$/, dependencies: ["day"] },
  ],
});
