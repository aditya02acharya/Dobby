import { defineConfig } from "@playwright/test";

/** Two people can test at the same time when each has a port, and with it a build, of their own. */
const port = Number(process.env["E2E_PORT"] ?? 5199);
const build = `node_modules/.tmp/e2e-${port}`;
/** The specimen page is not part of the built app, so it comes from the development server. */
export const SPECIMEN = `http://127.0.0.1:${port + 1}/fixtures/specimen.html`;

// Tests run against the built app with fixtures behind it, and the clock of the fixtures' story.
export default defineConfig({
  testDir: "e2e",
  outputDir: `test-results/${port}`, // a run begins by emptying it
  fullyParallel: true,
  forbidOnly: Boolean(process.env["CI"]),
  reporter: "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    timezoneId: "UTC",
    locale: "en-GB",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true } },
  ],
  webServer: [
    {
      command: `npx vite build --outDir ${build} --logLevel warn && npm run preview:fixtures -- --outDir ${build} --port ${port} --strictPort`,
      url: `http://127.0.0.1:${port}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    { command: `npm run dev:fixtures -- --port ${port + 1} --strictPort`, url: SPECIMEN, reuseExistingServer: false },
  ],
});
