import { describe, expect, it } from "vitest";
import { hasWordsToSend } from "@/views/job/answer/copy";
import { answerOf } from "@/views/job/answer/DirectAnswer";
import { waysOf } from "@/views/job/bench/Tools";
import { deliverable, version } from "../fixtures/build.ts";
import { forms } from "../fixtures/jobs/forms.ts";

const made = [version(1, "09:00")];
const ways = (...files: ReturnType<typeof deliverable>[]) => {
  const { first, rest } = waysOf({ id: "job", deliverables: files }, files[0]!, 1);
  return [first && `${first.words} ${/format=(\w+)/.exec(first.href)?.[1]}`, rest.map(({ words }) => words)];
};

const text = (used: "here" | "paper" | "elsewhere") => deliverable("del_a", "document", "A", "a.md", made, { used });

describe("what somebody does with a file first", () => {
  it("is nothing where it is read here, the PDF for paper, and the file for another program", () => {
    expect(ways(text("here"))).toEqual([null, ["Word document", "PDF", "Plain text with its marks"]]);
    expect(ways(text("paper"))).toEqual(["PDF to print pdf", ["Word document", "Plain text with its marks"]]);
    expect(ways(text("elsewhere"))).toEqual(["Download docx", ["PDF", "Plain text with its marks"]]);
  });

  it("is the PDF that stands beside a picture for paper, and nothing where there is none", () => {
    const picture = deliverable("del_p", "design", "P", "p.png", made, { used: "paper" });
    const pdf = deliverable("del_q", "design", "P", "p.pdf", made, { used: "paper", same_as: "del_p" });
    expect(ways(picture, pdf)).toEqual(["PDF to print pdf", ["p.png"]]);
    expect(ways(picture)).toEqual([null, ["png"]]);
    expect(ways(picture, { ...pdf, stale_reason: "p.png was changed after it." }), "left behind by a change").toEqual([null, ["png"]]);
  });

  it("is left to a page that prints itself", () => {
    expect(ways(deliverable("del_s", "document", "S", "s.html", made, { used: "paper" }))).toEqual([null, ["Download the page"]]);
  });
});

describe("a direct answer", () => {
  it("is the one file there is, with its other forms, and no answer when there are several", () => {
    const owl = forms.find(({ detail }) => detail.id === "job_owl")!.detail;
    expect(answerOf(owl)?.id).toBe("del_owl");
    expect(answerOf({ ...owl, deliverables: owl.deliverables.map((each) => ({ ...each, same_as: null })) })).toBeNull();
    expect(answerOf({ ...owl, mode: "substantial" })).toBeNull();
  });

  it("has words to send only in a block that says so", () => {
    expect(hasWordsToSend("Send it.\n\n```copy\nDear\n```")).toBe(true);
    expect(hasWordsToSend("~~~Copy the letter\nDear\n~~~")).toBe(true);
    expect(hasWordsToSend("```\ncopy\n```\ncopy")).toBe(false);
  });
});
