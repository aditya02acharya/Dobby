import { describe, expect, it } from "vitest";
import { jobSearch, setupSearch, signInSearch } from "@/app/search";

describe("search params", () => {
  it("keeps what it can use and drops the rest", () => {
    expect(jobSearch({ clause: 5, claim: "3", version: -1, panel: "nothing", other: 1 })).toEqual({ clause: "5", claim: 3 });
    expect(setupSearch({ part: "models", model: "gw/a" })).toEqual({ part: "models", model: "gw/a" });
  });

  it.each(["https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"])("does not lead to %s", (next) => {
    expect(signInSearch({ next })).toEqual({});
  });
});
