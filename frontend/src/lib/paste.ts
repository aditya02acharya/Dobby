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
  /** What a program stopped with, when it was pasted together with the program. That is a file of its own. */
  trace?: string;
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
  /^(?:Thanks|Thank you|Danke|Vielen Dank|Kind regards|Best regards|Regards|Best|Cheers|Yours \w+|Viele Grüße|Mit freundlichen Grüßen|Cordialement)[,.!]?\s*$/i;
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

/** "Code:" or "I get:", between two things that were pasted together. */
const LABEL = /^\p{Lu}[\p{L} ]*:\s*$/u;
/** What a query, a macro or a console begins with, in words that could begin a sentence. */
const NO_SENTENCE =
  /^(?:import|from \S+ import|option|select|insert into|delete from|update \S+ set|(?:create|alter|drop) (?:table|view|index|function|procedure)|dim|on error|exception in|unhandled|uncaught)\b/i;
const ASKS = /^(?:please|fix|can|could|why|what|how|bitte|kannst|könntest|warum|wieso|weshalb|was|wie|woran)\s/i;
const howManyWords = (line: string) => line.trim().split(/\s+/).length;
const isPlain = (line: string) =>
  /^[\p{L}\d]/u.test(line) && !CODE.test(line) && !TRACE.test(line) && !LOG.test(line) && !HEADER.test(line);
/** Many people end a question with nothing. It is one all the same when it has enough words and no signs of a program. */
const isSentence = (line: string, enough = 5) =>
  /^\p{L}/u.test(line) && isPlain(line) && !NO_SENTENCE.test(line) && !line.includes('"""') &&
  ((howManyWords(line) >= 3 && /[.?!:]\s*$/.test(line)) || LABEL.test(line) ||
    (howManyWords(line) >= (ASKS.test(line) ? 2 : enough) && !/[={}<>|\\;]|\(\s*$/.test(line)));
/** "Hi" before a question, or "Thanks" and a name behind it. */
const isGreeting = (line: string) => isPlain(line) && howManyWords(line) <= 3 && /^[\p{L}\s,.!'’-]+$/u.test(line);

const MOST_SAID = 8; // lines

/** How many of these lines, from the first on, are what the person says. A greeting counts only with a sentence behind it. */
function saidFirst(lines: readonly string[], enough: number): number {
  let said = 0;
  for (const [number, line] of lines.slice(0, MOST_SAID * 2).entries()) {
    if (isSentence(line, enough)) said = number + 1;
    else if (line.trim() !== "" && !isGreeting(line)) break;
  }
  return said;
}

const GAP = /(?:\r?\n[ \t]*){2,}/;
/** Where the paragraphs begin, at the end of a text, in which the person says something. The name under a "Thanks" counts only with one. What is indented belongs to the program. */
function saidLast(text: string): number | null {
  let [found, below]: [number | null, number] = [null, text.length];
  for (const { index, 0: gap } of [...text.matchAll(new RegExp(GAP, "g"))].toReversed()) {
    const lines = written(text.slice(index + gap.length, below).split("\n"));
    below = index;
    if (/[ \t]$/.test(gap) || lines.length > MOST_SAID || !lines.every((line) => isSentence(line) || isGreeting(line))) break;
    const [first] = lines;
    if (first && (isSentence(first) || CLOSING.test(first))) found = index + /^\r?\n/.exec(gap)![0].length;
  }
  return found;
}

/** Far enough from the end to hold eight sentences and the gap before them. */
const TAIL = 4_000;

/** Where a trace begins, with the command before it when that was copied too. */
const TRACE_BEGINS =
  /^(?:(?:\$|>|PS [^>\n]*>|[A-Z]:\\[^>\n]*>) ?\S[^\n]*\r?\n)?(?:Traceback \(most recent call last\):|(?:file:\/\/|node:|\/|[A-Z]:\\)\S*:\d+[ \t]*$|Exception in thread |(?:Uncaught )?[\w.$]*(?:Error|Exception)\b[^\n]*\r?\n\s+at )/gm;
/** A trace stands at one end of a program, and none is longer than this. */
const LONGEST_TRACE = 200_000;

function isTrace(text: string): boolean {
  const lines = written(text.split(/\r?\n/));
  return howMany(lines, TRACE) / lines.length > 0.2;
}

const PROMPT = /^(?:\([\w.-]+\) ?)?(?:\$|>|PS [^>]*>|[A-Z]:\\[^>]*>|[\w.-]+@[\w.-]+[^$#]*[$#]) ?\S/;
const MOST_PRINTED = 200; // lines
/** Belongs to a program and is nothing that it prints. */
const WRITTEN = /[=[\]{}_]|^(?:end|fi|done|esac|eof|export|require|type|import)\b/i;
/** "Reading the file ..." */
const PROGRESS = /(?:\.\.|…)\s*$/;

/** Where the console begins that shows the trace at `at`: with the command, or behind the last gap when only what the program printed was copied. */
function consoleBefore(text: string, at: number): number {
  if (PROMPT.test(text.slice(at, at + 1_000))) return at;
  const lines = text.slice(Math.max(0, at - TAIL * 4), at).split("\n").slice(0, -1);
  let [begins, found, isPrinted] = [at, at, true];
  for (const line of lines.slice(-MOST_PRINTED).toReversed()) {
    const between = begins;
    begins -= line.length + 1;
    if (PROMPT.test(line)) return kindOf(text.slice(between, at)) === "code" ? found : begins;
    if (line.trim() !== "") isPrinted &&= isPlain(line) && !WRITTEN.test(line) && (!isSentence(line) || PROGRESS.test(line));
    else if (isPrinted) found = between;
  }
  return found;
}

/** Where a program and what it stopped with meet, or null. Together they would be neither a program that runs nor a trace. */
function meeting(text: string): { at: number; traceFirst: boolean } | null {
  const beginning = text.slice(0, LONGEST_TRACE);
  const last = [...beginning.matchAll(TRACE_BEGINS)].at(-1);
  // The first gap behind the last trace. Node.js leaves one in the middle, before the error itself.
  for (const { index, 0: gap } of last ? beginning.slice(last.index).matchAll(new RegExp(GAP, "g")) : []) {
    const at = last!.index + index + gap.length - /[ \t]*$/.exec(gap)![0].length;
    if (isTrace(text.slice(0, at)) && kindOf(text.slice(at)) === "code") return { at, traceFirst: true };
  }
  const from = Math.max(0, text.length - LONGEST_TRACE);
  for (const { index } of text.slice(from).matchAll(TRACE_BEGINS)) {
    const at = consoleBefore(text, from + index);
    if (at > 0 && isTrace(text.slice(at)) && kindOf(text.slice(0, at)) === "code") return { at, traceFirst: false };
  }
  return null;
}

/** Tells the person's question, the program and its trace from each other, which they pasted in one go. */
export function readPaste(text: string): Paste {
  const met = meeting(text);
  if (!met) return withoutWords(text);
  const [first, second] = [withoutWords(text.slice(0, met.at)), withoutWords(text.slice(met.at))];
  const [code, trace] = met.traceFirst ? [second, first] : [first, second];
  return { what: "code", words: [...first.words, ...second.words], file: code.file, trace: trace.file };
}

/** Tells the person's question from the code, trace or table that they pasted with it. */
function withoutWords(text: string): Paste {
  const words: string[] = [];
  let [start, end] = [0, text.length];
  const first = text.slice(0, TAIL).split("\n");
  // No trace begins with words, and some programs do.
  const before = saidFirst(first, kindOf(text) === "trace" ? 3 : 5);
  if (before > 0) {
    // The first line of the material keeps its own indentation.
    const gap = first.slice(before).findIndex((line) => line.trim() !== "");
    const behind = first.slice(0, before + Math.max(gap, 0)).reduce((sum, line) => sum + line.length + 1, 0);
    const what = gap < 0 ? "nothing" : kindOf(text.slice(behind));
    // Without a gap, a console could have printed it.
    if (gap > 0 ? MADE.has(what) : what === "code") {
      words.push(...written(first.slice(0, before)).map((line) => line.trim()));
      start = behind;
    }
  }
  const from = Math.max(start, text.length - TAIL);
  const after = saidLast(text.slice(from));
  if (after !== null && MADE.has(kindOf(text.slice(start, from + after)))) {
    words.push(...written(text.slice(from + after).split("\n")).map((line) => line.trim()));
    end = from + after;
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

/** What the program is called where it ran, when its trace quotes a line that stands there in it. A patch for
 * "pasted-code.py" would fit nothing that the person has. */
export function nameInTrace(code: string, trace: string): string | null {
  const lines = code.split(/\r?\n/);
  for (const [, path, line, quoted] of trace.matchAll(/^\s*File "([^"\n]+)", line (\d+).*\r?\n[ \t]*(\S.*)$/gm)) {
    if (lines[Number(line) - 1]?.trim() === quoted!.trim()) return path!.split(/[\\/]/).at(-1)!;
  }
  return null;
}

/** The name, or "contract (2).docx" beside one of the same name. */
export function freeName(name: string, taken: readonly string[]): string {
  const [, stem = name, ending = ""] = /^(.+?)(\.[^.]+)?$/.exec(name) ?? [];
  let free = name;
  for (let number = 2; taken.includes(free); number += 1) free = `${stem} (${number})${ending}`;
  return free;
}
