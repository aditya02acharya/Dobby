import { describe, expect, it } from "vitest";
import type { Claim, Evidence } from "@/api/contract";
import { judgedWords } from "@/lib/judges";
import { speaks } from "@/lib/speaks";
import { sentWords } from "@/views/job/Outcome";
import { claim, passage } from "../fixtures/build.ts";
import { offer } from "../fixtures/jobs/results.ts";

const of = (more: Partial<Evidence>) => speaks(claim(1, "It is so", [passage(1, "so it is", more)]));
const own = (more: Partial<Claim>) => speaks(claim(1, "It is so", [], more));

describe("what is said of a statement", () => {
  it("is nothing when a source has it and was read against it", () => {
    expect(of({})).toBe("");
    expect(of({ located: "normalised" })).toBe("");
    expect(own({ kind: "calculation", working: "2 + 2 = 4" })).toBe("");
    expect(own({ kind: "interpretation", inputs: [2] })).toBe("");
  });

  it.each([
    [{ support: "partial" }, /only part/],
    [{ support: "overstated" }, /more than its source/],
    [{ support: "contradicted" }, /contradicts/],
    [{ support: "not_judged" }, /Nobody has judged/],
    [{ support: "error" }, /could not be judged/],
    [{ support: "insufficient" }, /does not show/],
    [{ located: "near" }, /other words/],
    [{ located: "not_found" }, /not in the source/],
  ] as const)("is a sentence for %o", (more, words) => expect(of(more)).toMatch(words));

  it("names another date before it speaks of other words", () => {
    expect(of({ located: "near", warnings: ["Date differs: the quote has 31 January, the source has 15 January."] })).toMatch(/another date/);
  });

  it("is a sentence for what stands on nothing", () => {
    expect(own({ kind: "finding" })).not.toBe("");
    expect(own({ kind: "estimate" })).not.toBe("");
    expect(own({ kind: "unknown" })).not.toBe("");
    expect(own({ kind: "interpretation" })).not.toBe("");
    const working = (warning: string) => own({ kind: "calculation", working: "2 + 2 = 5", warnings: [warning] });
    expect(working("The working does not add up: 2 + 2 is 4, not 5.")).toMatch(/not add up/);
    expect(working("Number differs: the claim has 6, the passage has 5.")).toMatch(/something else/);
    expect(working("Not in the inputs: the working uses 2, which no input states."), "sums that are right").toBe("");
  });

  it("tells of the passage that contradicts, although another supports it", () => {
    expect(speaks(claim(1, "a", [passage(1, "a"), passage(2, "b", { support: "contradicted" })]))).toMatch(/contradicts/);
  });
});

describe("at the end", () => {
  it("says how many people got something, once", () => {
    expect(sentWords(offer.detail.actions)).toBe("Sent to two people.");
  });

  it("says who judged only what a model judged", () => {
    expect(judgedWords(offer.detail.checks, [])).toMatch(/^20 checks passed\. .*2.* judged 4 of them\.$/);
    expect(judgedWords(offer.detail.checks.filter(({ method }) => method === "code"), [])).toBe("16 checks passed.");
  });
});
