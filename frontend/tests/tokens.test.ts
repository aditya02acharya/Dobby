import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

/** Custom properties of the first block that follows `selector`. */
function tokensAfter(css: string, selector: string): Record<string, string> {
  const start = css.indexOf("{", css.indexOf(selector));
  const block = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries(Array.from(block.matchAll(/(--[\w-]+):\s*([^;]+);/g), ([, name, value]) => [name!, value!]));
}

it("has the same dark tokens for the system's choice and the person's", () => {
  const css = readFileSync("src/styles/tokens.css", "utf8");
  const system = tokensAfter(css, ':root:not([data-theme="light"])');
  const chosen = tokensAfter(css, ':root[data-theme="dark"]');
  expect(Object.keys(system).length).toBeGreaterThan(10);
  expect(chosen).toEqual(system);
});
