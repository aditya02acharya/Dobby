import { describe, expect, it } from "vitest";
import { cellsAt, cellsNamed, formulaFromNeighbour, isTypedAmongFormulas } from "@/lib/cells";
import { answersIn, claimsOf } from "@/lib/clauses";
import { searchable } from "@/lib/findWords";
import { setBy, sourceRuleWords } from "@/lib/limits";
import { withSources } from "@/views/job/answer/copy";
import { checkMark, originMark } from "@/views/job/brief/standing";
import { differs, readTable } from "@/views/job/why/ProofTable";
import { placeIn } from "@/views/job/why/SourceReader";
import { closesWhen } from "@/views/job/why/Why";
import { shapesOf } from "@/views/job/sheet/shape";
import { check, limits, ME, passage } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { lease } from "../fixtures/jobs/finished.ts";
import { handbook } from "../fixtures/jobs/working.ts";

const contentOf = (id: string, version: number) => depot.contents.find((each) => each.deliverable_id === id && each.version === version)!;
const paper = contentOf("del_paper", 6);
const workbook = contentOf("del_workbook", 4);

const file = (kind: "document" | "slides" | "software", media_type: string) => ({ kind, media_type });

describe("words quoted from a text", () => {
  const text = "The **next cheapest** costs\n£2.35m[^c2] more, it “seems”.";
  const at = (words: string) => {
    const place = searchable(text)(words);
    return place && text.slice(place.from, place.to);
  };

  it("are found although the text has marks, numbers of claims and other spacing", () => {
    expect(at("next cheapest costs £2.35m more")).toBe("next cheapest** costs\n£2.35m[^c2] more");
    expect(at('it "seems"')).toContain("seems");
  });

  it("are not found when they are not there", () => {
    expect(at("the next dearest")).toBeNull();
    expect(at("")).toBeNull();
  });
});

describe("a passage in the text of its source", () => {
  const text = "One. Two three. Two three.";

  it("is where its offsets say, if the words agree", () => {
    expect(placeIn(text, passage(1, "Two three", { start: 16, end: 25 }), searchable(text))).toEqual({ from: 16, to: 25 });
  });

  it("is looked for when the source was read again and the offsets are off", () => {
    expect(placeIn(text, passage(1, "Two three", { start: 1, end: 9 }), searchable(text))).toEqual({ from: 5, to: 14 });
  });
});

describe("answersIn", () => {
  it("puts the number of a line beside the words that a reviewer quoted for it", () => {
    const { places, claims } = answersIn(paper, depot.detail);
    expect(places.map(({ clause, from }) => [clause.number, paper.text!.slice(from, from + 8)])).toEqual([
      [1, "Option B"],
      [3, "Pennard "],
    ]);
    expect([...claims.get("cl_3")!]).toContain(4);
  });

  it("lists claims in the order of the text, and then those that only belong to the file", () => {
    expect(claimsOf({ id: "del_paper" }, paper, depot.detail.claims).map((claim) => claim.number)).toEqual([1, 4, 2, 3, 5, 6, 7]);
    expect(claimsOf({ id: "del_workbook" }, workbook, depot.detail.claims).map((claim) => claim.number)).toEqual([2]);
  });
});

describe("cells", () => {
  it("are read from the words of a check, on the sheet it names", () => {
    expect(cellsNamed("Running costs, cell D7 holds a typed number", workbook.sheet)).toEqual([{ sheet: 0, row: 6, column: 3 }]);
    expect(cellsNamed("Capital, cell B9 is off", workbook.sheet)).toEqual([{ sheet: 1, row: 8, column: 1 }]);
    expect(cellsAt("'Running costs'!D7", workbook.sheet)).toEqual([{ sheet: 0, row: 6, column: 3 }]);
    expect(cellsAt("Running costs!D7:E8", workbook.sheet), "a name with a space, and a block of cells").toHaveLength(4);
    expect(cellsAt("Gone!D7", workbook.sheet)).toEqual([]);
    expect(cellsAt("Capital!A:C", workbook.sheet), "nothing it can read").toEqual([]);
  });

  it("know that a number was typed where their neighbours have a formula, and which it should be", () => {
    const sheet = workbook.sheet[0]!;
    expect(isTypedAmongFormulas(sheet, 6, 3)).toBe(true);
    expect(isTypedAmongFormulas(sheet, 1, 3)).toBe(false);
    expect(formulaFromNeighbour(sheet, 6, 3)).toBe("=D2*D3/100");
  });
});

describe("a proof written as a table", () => {
  const { head, rows } = readTable(String.raw`| | Expected | Actual |
|---|--:|--:|
| B7 | **5** | 5 |
| a\|b | 6 | 0 |`);

  it("is read without its marks", () => {
    expect(head).toEqual(["", "Expected", "Actual"]);
    expect(rows).toEqual([["B7", "5", "5"], ["a|b", "6", "0"]]);
  });

  it("shows which rows do not agree", () => {
    expect(rows.map(differs)).toEqual([false, true]);
  });
});

describe("the ways to show a file", () => {
  const none = { text: null, sheet: [] };

  it("starts with the one that is closest to what will be delivered", () => {
    expect(shapesOf(file("document", "text/markdown"), { page_count: 3 }, { text: "a", sheet: [] })).toEqual(["text", "pages"]);
    expect(shapesOf(file("slides", "x"), { page_count: 3 }, { text: "a", sheet: [] })).toEqual(["pages", "text"]);
    expect(shapesOf(file("document", "x"), { page_count: 0 }, workbook)).toEqual(["workbook"]);
    expect(shapesOf(file("software", "application/zip"), { page_count: 0 }, none)).toEqual(["site", "code"]);
    expect(shapesOf(file("software", "application/zip"), { page_count: 0 }, none, false)).toEqual(["code"]);
    expect(shapesOf(file("software", "text/x-python"), { page_count: 0 }, { text: "a", sheet: [] })).toEqual(["code"]);
    expect(shapesOf(file("document", "x"), { page_count: 0 }, none)).toEqual(["nothing"]);
  });
});

describe("words", () => {
  it("say when a gap closes, once", () => {
    expect(closesWhen("Closes when you add the file.")).toBe("Closes when you add the file.");
    expect(closesWhen("The check passes")).toBe("Closes when the check passes.");
    expect(closesWhen(" ")).toBe("");
  });

  it("say which line of the brief set a limit", () => {
    expect(setBy("source_mode", handbook.detail)).toBe("Set by line 1");
    expect(sourceRuleWords(limits({ source_mode: "supplied_only" }))).toBe("only the files you supply");
  });

  it("say of a line only what is unusual, and how it stands only while the job rests", () => {
    const [line] = depot.detail.brief.clauses;
    const failing = { checks: [check("a", 1, "It is right", "failed"), check("b", 1, "It is there", "passed")] };
    expect(checkMark(line!, { ...failing, status: "running" })).toBeNull();
    expect(checkMark(line!, { ...failing, status: "waiting" })?.words).toBe("Not met");
    const unmade = { checks: [check("a", 1, "It is right", "not_run")] };
    expect(checkMark(line!, { ...unmade, status: "paused" })).toBeNull();
    expect(checkMark(line!, { ...unmade, status: "partial" })?.words).toBe("Not checked");
    expect(originMark({ ...line!, origin: "written" }, ME)).toBeNull();
    expect(originMark({ ...line!, origin: "read", command_id: "cmd_1" }, ME)?.words).toBe("Read from your words");
    expect(originMark({ ...line!, origin: "kept", kept_by: ME }, ME)?.words).toBe("From your preferences");
  });

  it("copy an answer with the source it rests on", () => {
    const { claims, sources } = lease.detail;
    const copied = withSources(lease.contents.at(-1)!.text!, claims, sources);
    expect(copied).not.toMatch(/\[\^c|\*\*/);
    expect(copied).toMatch(/\n\nSource: Lease of Ferrow Lane depot, 2014, Clause 8\.2/);
  });
});
