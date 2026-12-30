// What becomes of a paste. No model is asked: the shape of the text decides, so that the answer is
// there at once and is the same every time. `tests/paste.test.ts` holds the cases it was made from.

import { MARKER } from "./brief";

/** What a text is, by its shape. The first three stay words; anything else becomes a file. */
export type PasteKind =
  | "nothing" | "inline" | "lines"
  | "code" | "diff" | "trace" | "log" | "table" | "json" | "settings" | "message" | "text";

export interface Paste {
  what: PasteKind;
  /** The person's own sentences, which stood before or after the material. */
  words: string[];
  /** The material, character for character. Empty when the whole paste stays words. */
  file: string;
}

const MANY_LINES = 25;
const MANY_ITEMS = 60;
const MUCH_TEXT = 2_000;
const LONG_ITEM = 240;
/** What is written at the start of a very large paste says enough about the rest. */
const LOOKED_AT = 2_000_000;

const DIFF = /^(?:diff --git |@@ .* @@|\+\+\+ |--- [ab]\/)/;
const TRACE =
  /^(?:Traceback \(most recent call last\)|\s+at \S.{0,400}:\d+(?::\d+)?\)?\s*$|\s+at [\w$.<>]+\([^)]{0,200}\)\s*$|\s+File ".{1,400}", line \d+|Caused by: |panic: )/;
const LOG =
  /^\[?(?:(?:\d{4}-\d\d-\d\d[T ])?\d\d:\d\d:\d\d)|^.{0,40}\b(?:ERROR|WARN(?:ING)?|INFO|DEBUG|FATAL|ERR!)(?=[\s:\]]|$)|^(?:> Task |#\d+ (?:\d|\[|DONE|CACHED|ERROR)|npm (?:ERR!|WARN)|FAIL(?:ED)?\b|\$ \S)|^\s*(?:error|warning|fatal)(?:\[\w+\]|\s\w+\d+)?:|^[ew]: /;
const HEADER = /^(?:From|To|Cc|Sent|Date|Subject|Von|An|Betreff|De|À|Objet): \S/i;
const SENDER = /^(?:From|Von|De): \S/i;
const GREETING = /^(?:Hi|Hello|Dear|Hallo|Liebe[rs]?|Bonjour)\b.{0,40},\s*$/i;
const CLOSING =
  /^(?:Thanks|Thank you|Kind regards|Best regards|Regards|Best|Cheers|Yours \w+|Viele Grüße|Mit freundlichen Grüßen|Cordialement)[,.!]?\s*$/i;
const TO_DOBBY = /^(?:Hi|Hello|Dear|Hey|Hallo)\s+Dobby\b/i;
const SETTING = /^\s*(?:export\s+)?[A-Za-z_][\w.]*=\S*$|^\s*\[[\w. -]+\]\s*$|^\s*#/;
const KEYED = /^\s*(?:-\s+)?[\w-]+:(?:\s|$)/;
const CODE =
  /^\s*<[/!]?[a-zA-Z][^>]{0,300}>|[;{}]\s*$|^\s*(?:def|class|import|from|return|const|let|var|function|public|private|if|for|while|SELECT|#include|package|fn|func)\b.{0,300}[:({;>=]|=>|^\s*[\w.$]+\s*(?:=|\+=|:=)\s*\S|^\s*[\w.$]+\([^\n]{0,300}\)\s*;?$|^\s*[}\])]+[;,]?\s*$|^\s*(?:\/\/|\/\*|\*\/)|^\\(?:begin|end)\{/;

const STAYS_WORDS: ReadonlySet<PasteKind> = new Set(["nothing", "inline", "lines"]);
const MADE: ReadonlySet<PasteKind> = new Set(["diff", "trace", "log", "table", "json", "settings", "code"]);

const written = (lines: readonly string[]) => lines.filter((line) => line.trim() !== "");
const howMany = (lines: readonly string[], shape: RegExp) => lines.filter((line) => shape.test(line.slice(0, 1_000))).length;

function separated(lines: readonly string[], mark: string): boolean {
  if (lines.length < 3) return false;
  const cells = lines[0]!.split(mark).length;
  if (cells < 2 || lines.some((line) => line.trimEnd().endsWith(";"))) return false;
  const same = lines.filter((line) => line.split(mark).length === cells).length / lines.length;
  // Sentences hold commas too. A cell is short and has no space after its comma.
  return same > 0.9 && (mark !== "," || howMany(lines, /, /) / lines.length < 0.2);
}

function isJson(text: string): boolean {
  if (!/^\s*[[{]/.test(text)) return false;
  if (text.length > LOOKED_AT) return /^\s*(?:\[\s*)?(?:\{\s*"|\[|["\d-])/.test(text);
  try {
    JSON.parse(text);
    return true;
  } catch {
    return false;
  }
}

export function kindOf(text: string): PasteKind {
  const lines = written(text.slice(0, LOOKED_AT).split(/\r?\n/));
  const all = lines.length;
  if (all === 0) return "nothing";
  if (all === 1) return text.length <= MUCH_TEXT ? "inline" : /[;{}]/.test(lines[0]!.slice(0, 1_000)) ? "code" : "text";
  if (howMany(lines, DIFF) >= 2) return "diff";
  const traced = howMany(lines, TRACE);
  const logged = howMany(lines, LOG);
  if (traced / all > 0.05) return "trace";
  const dense = howMany(lines, CODE);
  if (all >= 3 && logged / all > 0.5) return "log";
  if (all >= 3 && howMany(lines, /^\s*\|.*\|\s*$/) / all > 0.9) return "table";
  // Word puts a tab behind the bullet or the number of every item.
  if (howMany(lines.map((line) => line.replace(MARKER, "")), /\t\S/) / all > 0.9 && dense / all < 0.4) return "table";
  if (separated(lines, ",") || separated(lines, ";")) return "table";
  if (isJson(text)) return "json";
  if (howMany(lines, SETTING) === all && howMany(lines, /=/) > 0) return "settings";
  if (howMany(lines, KEYED) / all > 0.8 && howMany(lines, /^\s+[\w-]+:(?:\s|$)/) > 0) return "settings";
  if (/^\$ \S/.test(lines[0]!)) return "log";
  if (isMessage(lines)) return "message";
  const indented = lines.filter((line) => /^(?: {2,}|\t)\S/.test(line) && !MARKER.test(line)).length;
  if (dense >= 1 && (dense + indented) / all > 0.4 && (all >= 3 || dense === all)) return "code";
  if (all > MANY_LINES && (traced > 0 || logged > 0)) return "log";
  const listed = howMany(lines, MARKER) / all > 0.6 && all <= MANY_ITEMS && lines.every((line) => line.length <= LONG_ITEM);
  if (listed) return "lines";
  return all > MANY_LINES || text.length > MUCH_TEXT ? "text" : "lines";
}

/** Headers, or a greeting and a closing. "Dear Dobby" is a request. */
function isMessage(lines: readonly string[]): boolean {
  if (SENDER.test(lines[0]!) && howMany(lines.slice(0, 6), HEADER) >= 2) return true;
  return GREETING.test(lines[0]!) && !TO_DOBBY.test(lines[0]!) && lines.slice(-4).some((line) => CLOSING.test(line));
}

const isSentence = (line: string) =>
  /^\p{L}/u.test(line) && line.trim().split(/\s+/).length >= 3 && /[.?!:]\s*$/.test(line) &&
  !CODE.test(line) && !TRACE.test(line) && !LOG.test(line) && !HEADER.test(line);

/** The lines of a block, when they are a few plain sentences. */
function sentences(block: string): string[] | null {
  if (block.length > LONG_ITEM * 8) return null;
  const lines = written(block.split(/\r?\n/)).map((line) => line.trim());
  return lines.length > 0 && lines.length <= 8 && lines.every(isSentence) ? lines : null;
}

const GAP = /(?:\r?\n[ \t]*){2,}/;
/** Far enough from the end to hold eight sentences and the gap before them. */
const TAIL = 4_000;

/** Tells the person's question from the code, trace or table that they pasted with it. */
export function readPaste(text: string): Paste {
  const words: string[] = [];
  let [start, end] = [0, text.length];
  const before = GAP.exec(text.slice(0, TAIL));
  const asked = before && sentences(text.slice(0, before.index));
  if (asked && MADE.has(kindOf(text.slice(before.index + before[0].length)))) {
    words.push(...asked);
    // The first line of the material keeps its own indentation.
    start = before.index + before[0].search(/[ \t]*$/);
  }
  const from = Math.max(start, text.length - TAIL);
  const after = [...text.slice(from).matchAll(new RegExp(GAP, "g"))].findLast((gap) => text.slice(from + gap.index + gap[0].length).trim() !== "");
  if (after) {
    const last = sentences(text.slice(from + after.index));
    if (last && MADE.has(kindOf(text.slice(start, from + after.index)))) {
      words.push(...last);
      end = from + after.index + /^\r?\n/.exec(after[0])![0].length;
    }
  }
  const file = text.slice(start, end);
  const what = kindOf(file);
  return STAYS_WORDS.has(what) ? { what, words: [], file: "" } : { what, words, file };
}

const LANGUAGES: readonly (readonly [string, RegExp])[] = [
  ["html", /^\s*<(?:!doctype html|html)\b/i],
  ["xml", /^\s*<\?xml\b/],
  ["sh", /^#!.*\b(?:ba|z)?sh\b/],
  ["py", /^\s*(?:def \w+\(.*\).*:|class \w+.*:\s*$|from [\w.]+ import |import \w+(?:\.\w+)*(?: as \w+)?\s*$|if __name__ ==)/m],
  ["java", /^\s*(?:import java[\w.]*;|public (?:final |abstract )?(?:class|interface|enum) )/m],
  ["cs", /^\s*(?:using System[\w.]*;|namespace [\w.]+)/m],
  ["go", /^\s*(?:package \w+\s*$|func (?:\(\w+ \*?\w+\) )?\w+\()/m],
  ["rs", /^\s*(?:pub )?(?:fn \w+.*(?:->|\{)|use \w+::|impl\b)/m],
  ["cpp", /^\s*#include\s*[<"]/m],
  ["ts", /^\s*(?:export )?(?:interface \w+|type \w+ =|enum \w+)|\b(?:const|let) \w+: \w+/m],
  ["js", /^\s*(?:(?:export )?(?:const|let|var|function|async function) |import .* from |\/\/ )|=> \{|\bconsole\.log\(/m],
  ["sql", /^\s*(?:SELECT\b[\s\S]*?\bFROM\b|CREATE TABLE|INSERT INTO|UPDATE \w+ SET)/im],
  ["css", /^\s*[.#@]?[\w-]+(?:[ ,>:.#\w-]*)\{\s*$[\s\S]{0,200}^\s*[\w-]+:\s*[^;]+;/m],
  ["tex", /^\\(?:begin|documentclass|section)\{/m],
];

const NAMES: Partial<Record<PasteKind, string>> = {
  diff: "pasted-changes.diff",
  trace: "pasted-error.txt",
  log: "pasted-log.txt",
  json: "pasted-data.json",
  settings: "pasted-settings.txt",
  message: "pasted-message.txt",
};

/** Named after what it is: "pasted-code.py". `taken` are the names beside it. */
export function nameOf(what: PasteKind, text: string, taken: readonly string[] = []): string {
  const beginning = text.slice(0, 20_000);
  let name = NAMES[what] ?? "pasted-text.txt";
  if (what === "code") name = `pasted-code.${LANGUAGES.find(([, shape]) => shape.test(beginning))?.[0] ?? "txt"}`;
  if (what === "table") name = `pasted-table.${/^[^\n]*\t/.test(beginning) ? "tsv" : /^\s*\|/.test(beginning) ? "txt" : "csv"}`;
  return freeName(name, taken);
}

/** The name, or "contract (2).docx" beside one of the same name. */
export function freeName(name: string, taken: readonly string[]): string {
  const [, stem = name, ending = ""] = /^(.+?)(\.[^.]+)?$/.exec(name) ?? [];
  let free = name;
  for (let number = 2; taken.includes(free); number += 1) free = `${stem} (${number})${ending}`;
  return free;
}
