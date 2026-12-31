import { unzipSync } from "fflate";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { FileInfo } from "@/api/contract";
import type { Item } from "@/components/material/handing";
import { asMaterials, handTo, hasToBeSeen, itemsAt, letterOf, missing } from "@/components/material/handing";
import { troublesOf } from "@/components/material/trouble";
import { insert, linesOf } from "@/lib/brief";
import { foldersOf, isProject, pack, sourceOf } from "@/lib/folder";
import { offerFor } from "@/lib/offers";
import type { PasteKind } from "@/lib/paste";
import { forgetDrafts } from "@/lib/useDraft";
import type { Handed } from "@/lib/uses";
import { guessUse, usesFor } from "@/lib/uses";
import { file, receipt } from "../fixtures/build.ts";

const handed = (name: string, what?: PasteKind): Handed => ({ file: file("f", name), what });

const chosen = (paths: string[]) =>
  paths.map((path) => Object.defineProperty(new File([path], path.split("/").at(-1)!), "webkitRelativePath", { value: path }));

const item = (info: FileInfo, more: Partial<Item> = {}): Item => ({
  key: 0, name: info.name, size: 1, how: "uploaded", file: info, sent: 0, problem: null, use: null, quotable: null, showSecrets: false, group: "", replaces: null, ...more,
});

describe("the guess of what something is for", () => {
  it.each([
    ["ledger.py", "", "change"],
    ["ledger.py", "Find why it fails, and fix it.", "change"],
    ["ledger.py", "Explain what this program does", null],
    ["ledger.py", "Compare these", null],
    ["ledger.py", "Explain why it fails, and repair it", "change"],
    ["ventas.ipynb", "¿Cuánto más vendió diciembre que noviembre?", null],
    ["ventas.ipynb", "Is the last figure correct?", null],
    ["ledger.py", "Can you correct the dates?", "change"],
    ["ledger.py", "Erkläre mir, was dieses Programm macht.", null],
    ["ledger.py", "Ich möchte verstehen, wie die Summe entsteht.", null],
    ["ledger.py", "Erkläre den Fehler und behebe ihn.", "change"],
    ["ledger.py", "Erkläre die Änderungen.", null],
    ["ledger.py", "In dieser Fassung läuft es zu langsam.", "change"],
    ["ledger.py", "Baue eine Prüfung der Summen ein.", "change"],
    ["ledger.py", "Füge eine Funktion ein, die zwei Jahre vergleicht.", "change"],
    ["board.pptx", "Eight slides in our look", "look"],
    ["board.pptx", "Make it look like this deck", "look"],
    ["board.pptx", "Update this deck with the Q4 figures", "change"],
    ["board.pptx", "Summarise this deck", null],
    ["board.pptx", "A report on how fares change", null],
    ["brand.potx", "Eight slides for the board", "look"],
    ["brand.potm", "Eight slides for the board", "look"],
    ["letter.dotm", "A letter to the council", "look"],
    ["show.ppsx", "Update these slides", "change"],
    ["contract.docx", "Translate this contract into German", "change"],
    ["handbook.pdf", "Answer the letter\nUse the handbook as background", "background"],
    ["handbook.pdf", "Use the terms as background", "background"],
    ["marking scheme.pdf", "Mark these essays", null],
    ["sales.csv", "Update the forecast", null],
  ] as const)("%s, “%s”: %s", (name, words, use) => expect(guessUse(handed(name), words, [handed(name)])).toBe(use));

  it("takes one of several files for background only when it is named", () => {
    const words = "Use the handbook as background";
    const both = [handed("handbook 2026.pdf"), handed("letter.pdf")];
    expect(guessUse(handed("handbook 2026.pdf"), words, both)).toBe("background");
    expect(guessUse(handed("letter.pdf"), words, both)).toBeNull();
  });

  it.each([
    ["Eight slides from the trial report, in the look of brand.pptx", [null, "look"]],
    ["Use brand.pptx as the template for slides from the trial report", [null, "look"]],
    ["Eight slides from the trial report with brand.pptx as the template", [null, "look"]],
    ["Eight slides in the look of the brand, from the trial report", [null, "look"]],
    ["Eight slides from the trial report in our look", [null, null]],
    ["Update this deck with the figures of the trial report", [null, "change"]],
    ["Shorten the report to a page", ["change", null]],
  ] as const)("knows which of two documents is meant: %s", (words, uses) => {
    const both = [handed("Library trial report.docx"), handed("brand.pptx")];
    expect(both.map((each) => guessUse(each, words, both))).toEqual(uses);
  });

  it("never offers to give back what cannot be written, or a look that is not there", () => {
    const all = (name: string) => Object.values(usesFor(handed(name))).flat();
    expect(all("scan.pdf")).toEqual(["facts", "background", "follow"]);
    expect(all("notes.md")).toContain("change");
    expect(all("notes.md")).not.toContain("look");
    expect(usesFor(handed("board.pptx")).suits[0]).toBe("look");
  });
});

describe("the one offer", () => {
  it("comes when the words point both ways, and not otherwise", () => {
    const deck = handed("board.pptx");
    expect(offerFor([deck], [deck], linesOf("Update our board deck in this look"), false)).toEqual({ kind: "deck", item: deck });
    expect(offerFor([deck], [deck], linesOf("Update our board deck"), false)).toBeNull();
    expect(offerFor([deck], [deck, handed("sales.csv")], linesOf("Find why the forecast is wrong, and fix it\nPresent it in our look"), false)).toBeNull();
    expect(offerFor([handed("a.pdf")], [handed("a.pdf")], linesOf("Update this report in our look"), false)).toBeNull();
  });

  it("makes a file of code that stands on the lines, unless somebody wanted it there", () => {
    const code = linesOf(Array.from({ length: 12 }, (_, index) => `total_${index} = compute(${index});`).join("\n"));
    expect(offerFor([], [], code, false)).toEqual({ kind: "lines", what: "code" });
    expect(offerFor([], [], code, true)).toBeNull();
    expect(offerFor([], [], linesOf(Array.from({ length: 12 }, (_, index) => `The report covers depot ${index}`).join("\n")), false)).toBeNull();
  });
});

describe("a folder", () => {
  it("with a program is one project, without what the program makes", async () => {
    const [shop] = foldersOf(chosen(["shop/app.py", "shop/node_modules/a/b.js", "shop/dist/app.js", "shop/.DS_Store", "shop/docs/read me.md"]));
    expect(isProject(shop!)).toBe(true);
    const source = sourceOf(shop!);
    expect(source.leftOut).toEqual(["node_modules", "dist"]);
    const zip = await pack(source);
    expect(zip.name).toBe("shop.zip");
    const members = unzipSync(new Uint8Array(await zip.arrayBuffer()));
    expect(Object.keys(members)).toEqual(["shop/app.py", "shop/docs/read me.md"]);
    expect(new TextDecoder().decode(members["shop/app.py"])).toBe("shop/app.py");
  });

  it("of documents is its files, also those in a folder called build", () => {
    const [plans] = foldersOf(chosen(["plans/a.pdf", "plans/build/b.pdf"]));
    expect(isProject(plans!)).toBe(false);
    expect(plans!.files).toHaveLength(2);
  });
});

describe("what somebody has to know about a file", () => {
  it("is nothing when it was read whole", () => expect(troublesOf(file("f", "a.csv", { receipt: receipt("3 sheets") }))).toEqual([]));

  it("names gaps, passwords and secrets, and never a value", () => {
    expect(troublesOf(file("f", "a.pdf", { readable: false, note: "It has a password." }))).toEqual([{ strong: "It has a password." }]);
    const photo = { readable: false, note: "This is a picture. It has no text to quote." };
    expect(troublesOf(file("f", "a.jpg", { ...photo, media_type: "image/jpeg" }))).toEqual([]);
    expect(troublesOf(file("f", "a.pdf", photo))).toEqual([{ strong: photo.note }]);
    const secrets = [2, 3].map((line) => ({ kind: "password", member: ".env", line, last: "9f2c" }));
    expect(troublesOf(file("f", "shop.zip", { receipt: receipt("", { secrets }) }))).toEqual([
      { strong: ".env has 2 values that look like secrets.", rest: "Hidden from the models." },
    ]);
    expect(troublesOf(file("f", "notes.txt", { receipt: receipt("", { secrets: [{ kind: "token", member: "", line: 2, last: "" }] }) }))[0]?.strong).toBe("It has 1 value that looks like a secret.");
    expect(troublesOf(file("f", "a.txt", { receipt: receipt("", { secrets: [{ kind: "provider key", member: "", line: 2, last: "" }] }) }))[0]?.strong).toBe(
      "Line 2 looks like a key for a model provider.",
    );
  });
});

describe("the list of what is handed over", () => {
  afterEach(() => forgetDrafts());

  it("counts letters as a workbook counts columns, and leaves the others theirs when one goes", () => {
    expect([0, 25, 26, 701, 702].map(letterOf)).toEqual(["A", "Z", "AA", "ZZ", "AAA"]);
    vi.stubGlobal("fetch", async () => new Response(null, { status: 204 }));
    const hand = handTo("test");
    hand.receive(file("one", "one.csv"));
    hand.receive(file("two", "two.csv"));
    hand.remove(0);
    hand.receive(file("three", "three.csv"));
    expect(itemsAt("test").map(({ key }) => key)).toEqual([1, 2]);
    // A job starts with A, so what replaces a wrong first file has to be A here too.
    for (const key of [1, 2]) hand.remove(key);
    hand.receive(file("four", "four.csv"));
    expect(itemsAt("test").map(({ key }) => key)).toEqual([0]);
    vi.unstubAllGlobals();
  });

  it("never takes what was on its way for something else", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 204 }));
    const sent: (() => void)[] = [];
    vi.stubGlobal("XMLHttpRequest", class {
      upload = { addEventListener: () => undefined };
      heard: Record<string, () => void> = {};
      status = 201;
      responseText = "";
      open = () => undefined;
      setRequestHeader = () => undefined;
      addEventListener = (name: string, listener: () => void) => void (this.heard[name] = listener);
      // Too late to stop it: the server has it, and its answer still comes.
      abort = () => undefined;
      send = (body: File) => {
        this.responseText = JSON.stringify(file(body.name, body.name));
        sent.push(() => this.heard["load"]?.());
      };
    });
    const hand = handTo("late");
    hand.add([new File(["old"], "old.csv")]);
    hand.clear();
    hand.add([new File(["new"], "new.csv")]);
    await vi.waitFor(() => expect(sent).toHaveLength(2));
    sent[0]!();
    await new Promise((resolve) => setTimeout(resolve));
    expect(itemsAt("late")[0]!.file).toBeNull();
    sent[1]!();
    await vi.waitFor(() => expect(itemsAt("late")[0]!.file?.name).toBe("new.csv"));

    // The same for a folder that is still being packed.
    hand.clear();
    void hand.addFolder({ name: "shop", files: [{ path: "shop/app.py", file: new File(["x"], "app.py") }], leftOut: [] });
    hand.clear();
    hand.receive(file("table", "table.csv"));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(itemsAt("late")[0]).toMatchObject({ name: "table.csv", size: file("table", "table.csv").size_bytes });
    expect(sent).toHaveLength(2);
    vi.unstubAllGlobals();
  });

  it("is kept in the tab, and forgotten when the person signs out", () => {
    handTo("kept").receive(file("one", "one.csv"));
    expect(Object.keys(sessionStorage).some((key) => key.includes("kept"))).toBe(true);
    forgetDrafts();
    expect(itemsAt("kept")).toEqual([]);
    expect(Object.keys(sessionStorage).some((key) => key.includes("kept"))).toBe(false);
  });

  it("says of a guess that it is one, and leaves plain facts to the server", () => {
    const items = [item(file("deck", "a.pptx")), item(file("facts", "b.csv")), item(file("rules", "c.pdf"), { use: "follow", replaces: "B" })];
    expect(asMaterials(items, "In our look")).toEqual([{ file_id: "deck", guess: "look" }, { file_id: "facts" }, { file_id: "rules", use: "follow", replaces: "B" }]);
    // What somebody writes on the start sheet names things by its letters, also once one is gone.
    expect(asMaterials([{ ...items[1]!, key: 1 }], "Change B", true)).toEqual([{ file_id: "facts", letter: "B" }]);
    const lost = (name: string) => item(file("x", name), { name, file: null, problem: "This file is empty. Choose another file." });
    expect(missing([lost("x.csv")])).toBe("x.csv did not arrive. Its row says what to do.");
    expect(missing([lost("x.csv"), item(file("y", "y.csv")), lost("z.bin")])).toBe("x.csv and z.bin did not arrive. Their rows say what to do.");
  });
});

it("knows a scan for something that has to be seen, whatever the file is called", () => {
  const scan = receipt("1 page", { missing: [{ text: "It is a scan, so its words cannot be quoted.", act: "look" }] });
  expect(hasToBeSeen({ ...file("s", "invoice.docx"), receipt: scan })).toBe(true);
  expect(hasToBeSeen({ ...file("p", "photo.jpg"), media_type: "image/jpeg" })).toBe(true);
  expect(hasToBeSeen(file("r", "rows.csv"))).toBe(false);
  const heic = receipt("Photo", { missing: [{ text: "Nothing here opens HEIC photos.", act: "" }] });
  expect(hasToBeSeen({ ...file("h", "photo.heic"), media_type: "image/heic", receipt: heic })).toBe(false);
});

it("puts sentences on the lines at the caret, and the caret behind them", () => {
  const lines = linesOf("AB");
  const { lines: after, caret } = insert(lines, 1, 1, 1, ["one", "two"]);
  expect(after.map(({ text }) => text)).toEqual(["Aone", "twoB"]);
  expect(caret).toEqual({ line: 2, at: 3 });
});
