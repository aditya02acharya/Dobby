import { test as base, expect } from "@playwright/test";

/** Answers of the server that a test said it expects, such as a wrong passcode. */
export interface Refusals {
  expect(status: number, path: RegExp): void;
}

interface Refusal {
  status: number;
  path: RegExp;
}

/**
 * Every test fails on an answer of 400 or above that it did not expect, and on an error in the
 * page. That is how a wrong field or a missing route shows, wherever it happens.
 */
export const test = base.extend<{ refusals: Refusals }>({
  refusals: [
    async ({ page }, use) => {
      const expected: Refusal[] = [];
      const unexpected: string[] = [];
      page.on("response", (response) => {
        const { pathname } = new URL(response.url());
        if (response.status() < 400 || !pathname.startsWith("/api/")) return;
        if (expected.some(({ status, path }) => status === response.status() && path.test(pathname))) return;
        unexpected.push(`${response.status()} ${response.request().method()} ${pathname}`);
      });
      page.on("pageerror", (error) => unexpected.push(`page error: ${error.message}`));
      await use({ expect: (status, path) => expected.push({ status, path }) });
      expect(unexpected).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };
