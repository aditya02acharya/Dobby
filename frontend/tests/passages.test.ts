import { describe, expect, it } from "vitest";
import type { ChangedFile } from "@/api/contract";
import { changedPassages } from "@/lib/passages";

type Line = ChangedFile["lines"][number];
/** " same", "-removed" and "+added", as a comparison is usually written. */
const lines = (...written: string[]): Line[] => {
  let row = 0;
  return written.map((each) => {
    const kind = ({ " ": "same", "-": "removed", "+": "added" } as const)[each[0] as " " | "-" | "+"];
    return { kind, before: null, after: kind === "removed" ? null : (row += 1), text: each.slice(1) };
  });
};
const said = (...written: string[]) =>
  changedPassages(lines(...written)).map(({ under, stretches }) => [under, ...stretches.filter(({ changed }) => changed).map(({ before, after }) => `${before}>${after}`)]);

describe("the changed passages of a document", () => {
  it("stand under their heading or slide, with only the words that differ", () => {
    expect(said(" # Lease", "-Notice is six weeks.", "+Notice is three weeks.", " ", " ## Slide 2: Rent", " Same.", "-Rent is 40.", "+Rent is 45.")).toEqual([
      ["Lease", "six>three"],
      ["Slide 2: Rent", "40>45"],
    ]);
  });

  it("are what was added or taken out as well", () => {
    expect(said(" # Lease", "+A new line.", " Same.", "-An old line.")).toEqual([
      ["Lease", ">A new line."],
      ["Lease", "An old line.>"],
    ]);
  });

  it("know a heading that changed itself, and what stands under it after that", () => {
    expect(said(" # Lease", "-## Costs", "+## Rent", " Same.", "-Forty.", "+Fifty.")).toEqual([
      ["Lease", "Costs>Rent"],
      ["Rent", "Forty>Fifty"],
    ]);
  });

  it("leave out empty lines and the numbers of Dobby's own statements", () => {
    expect(said(" # Lease", "+", "-It is 1998.", "+It is 1998[^c1].")).toEqual([]);
  });

  it("do not name a slide that only moved", () => {
    expect(said("-## Slide 1: Fares", "+## Slide 1: New", "+", "+## Slide 2: Fares", " ", " Same.", "-## Slide 2: Zones", "+## Slide 3: Zones", " ", "-Two.", "+Three.").slice(1)).toEqual([
      ["Slide 3: Zones", "Two>Three"],
    ]);
  });

  it("do not stand under a heading that was taken out", () => {
    expect(said(" # Lease", "-## Costs", " Same.", "-Forty.", "+Fifty.").at(-1)).toEqual(["Lease", "Forty>Fifty"]);
  });

  it("claim no heading after lines that were left out of a long document", () => {
    const found = changedPassages([...lines(" # Lease", "+First.", " Same."), { kind: "same", before: 8_999, after: 9_000, text: "Same." }, { kind: "added", before: null, after: 9_001, text: "Last." }]);
    expect(found.map(({ under }) => under)).toEqual(["Lease", ""]);
  });
});
