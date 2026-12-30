import { describe, expect, it } from "vitest";
import type { Stretch } from "@/lib/diff";
import { compareTexts } from "@/lib/diff";

const changed = (stretches: Stretch[]) => stretches.filter((each) => each.changed).map(({ before, after }) => [before, after]);
const whole = (stretches: Stretch[], side: "before" | "after") => stretches.map((each) => each[side]).join("");

const long = (word: string) => Array.from({ length: 3_000 }, (_, index) => `${word}${index}`).join("\n");

describe("compareTexts", () => {
  it("finds a word in a line, and keeps both texts complete", () => {
    const [before, after] = ["Dear all,\n\nReply by 12 January 2027.\nThanks", "Dear all,\n\nReply by 15 January 2027.\nThanks"];
    const stretches = compareTexts(before, after);
    expect(changed(stretches)).toEqual([["12", "15"]]);
    expect(whole(stretches, "before")).toBe(before);
    expect(whole(stretches, "after")).toBe(after);
  });

  it("replaces an address or an amount as a whole", () => {
    expect(changed(compareTexts("Pay £1,200.50 to a@one.example", "Pay £1,250.50 to a@two.example"))).toEqual([
      ["£1,200.50", "£1,250.50"],
      ["a@one.example", "a@two.example"],
    ]);
  });

  it("joins changes that only a space separates, but not across a line", () => {
    expect(changed(compareTexts("the red bus stops", "the blue tram stops"))).toEqual([["red bus", "blue tram"]]);
    expect(changed(compareTexts("one\nsame\ntwo\n", "eins\nsame\nzwei\n"))).toHaveLength(2);
  });

  it("reports added and removed lines", () => {
    expect(changed(compareTexts("a\nb\n", "a\nnew\nb\n"))).toEqual([["", "new\n"]]);
    expect(changed(compareTexts("a\nb\n", "a\n"))).toEqual([["b\n", ""]]);
    expect(compareTexts("same", "same")).toEqual([{ before: "same", after: "same", changed: false }]);
    expect(compareTexts("", "")).toEqual([]);
  });

  it("gives up on texts that would take too long, instead of holding up the page", () => {
    expect(changed(compareTexts(long("a"), long("b")))).toHaveLength(1);
  });
});
