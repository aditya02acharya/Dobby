import { describe, expect, it } from "vitest";
import { cellsAt, cellsNamed, formulaFromNeighbour, isTypedAmongFormulas } from "@/lib/cells";
import { answersIn, claimsOf } from "@/lib/clauses";
import { searchable } from "@/lib/findWords";
import { setBy, sourceRuleWords } from "@/lib/limits";
import { withSources } from "@/views/job/answer/copy";
import { differs, readTable } from "@/views/job/why/ProofTable";
import { placeIn } from "@/views/job/why/SourceReader";
import { closesWhen } from "@/views/job/why/Why";
import { isText, shapesOf } from "@/views/job/sheet/shape";
import { limits, passage } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { lease } from "../fixtures/jobs/finished.ts";
import { handbook } from "../fixtures/jobs/working.ts";

const contentOf = (id: string, version: number) => depot.contents.find((each) => each.deliverable_id === id && each.version === version)!;
const paper = contentOf("del_paper", 6);
const workbook = contentOf("del_workbook", 4);

const file = (kind: "document" | "slides" | "software", media_type: string, filename = "file") => ({ kind, media_type, filename });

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

  it("shows a picture as a picture, also one that is drawn in words, whose code is one press away", () => {
    const drawn = { text: "<svg/>", sheet: [] };
    for (const kind of ["document", "software"] as const) expect(shapesOf(file(kind, "image/svg+xml"), { page_count: 0 }, drawn)).toEqual(["picture", "code"]);
    expect(shapesOf(file("document", "image/png"), { page_count: 1 }, none)).toEqual(["picture"]);
  });

  it("starts with the one that is closest to what will be delivered", () => {
    expect(shapesOf(file("document", "text/markdown"), { page_count: 3 }, { text: "a", sheet: [] })).toEqual(["text", "pages"]);
    expect(shapesOf(file("slides", "text/markdown"), { page_count: 3 }, { text: "a", sheet: [] })).toEqual(["pages", "text"]);
    expect(shapesOf(file("document", "x"), { page_count: 0 }, workbook)).toEqual(["workbook"]);
    expect(shapesOf(file("software", "application/zip"), { page_count: 0 }, none)).toEqual(["site", "code"]);
    expect(shapesOf(file("software", "application/zip"), { page_count: 0 }, none, false)).toEqual(["code"]);
    expect(shapesOf(file("software", "text/x-python"), { page_count: 0 }, { text: "a", sheet: [] })).toEqual(["code"]);
    expect(shapesOf(file("document", "x"), { page_count: 0 }, none)).toEqual(["nothing"]);
  });

  it("shows text for another program line by line, whoever made it", () => {
    const some = { text: "a", sheet: [] };
    for (const [type, name] of [["text/calendar", "a.ics"], ["application/json", "a.json"], ["text/plain", "a.srt"], ["text/x-python", "a.py"], ["application/xml", "a.xml"], ["application/yaml", "a.yaml"], ["application/octet-stream", "a.toml"], ["text/tab-separated-values", "a.tsv"]] as const) {
      expect(shapesOf(file("document", type, name), { page_count: 0 }, some)).toEqual(["code"]);
      expect(isText(file("document", type, name))).toBe(false);
    }
    for (const [type, name] of [["text/plain", "a.txt"], ["text/plain", "a.md"], ["text/plain", "Dear Mr. Okafor"], ["text/plain", "a"]] as const) {
      expect(shapesOf(file("document", type, name), { page_count: 0 }, some)).toEqual(["text"]);
      expect(isText(file("document", type, name))).toBe(true);
    }
    // Of a Word file nothing is sent but its pages, so no words of it can be marked.
    expect(isText(file("document", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "a.docx"))).toBe(false);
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

  it("copy an answer with the source it rests on", () => {
    const { claims, sources } = lease.detail;
    const copied = withSources(lease.contents.at(-1)!.text!, claims, sources);
    expect(copied).not.toMatch(/\[\^c|\*\*/);
    expect(copied).toMatch(/\n\nSource: Lease of Ferrow Lane depot, 2014, Clause 8\.2/);
  });
});
