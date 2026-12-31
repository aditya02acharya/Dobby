import type { DiffPart } from "@/api/contract";
import { MARKER } from "@/lib/manuscript/marks";

// A cutting is the few lines of a file that show what a version is: its beginning, or what changed.

export interface Span {
  text: string;
  as: "same" | "added" | "removed";
}

export interface Line {
  spans: Span[];
  /** Where it stands in the file as it is now, from 1. */
  number: number;
  isChanged: boolean;
}

/** The text of a version against the one before it, line by line. Without one before, all of it is the same. */
export function linesOf(parts: readonly DiffPart[], isCode = false): Line[] {
  const lines: Line[] = [];
  let spans: Span[] = [];
  let number = 1;
  /** `as`: whose line it is that ends here. One that is gone has no number of its own. */
  const end = (as: Span["as"]) => {
    const words = (isCode ? spans : withoutMarkers(spans)).filter(({ text }) => text !== "");
    // A rule between slides or under the head of a table is no line of the work.
    if (words.some(({ text }) => (isCode ? /\S/ : /[\p{L}\p{N}]/u).test(text))) lines.push(...apart(words, number, isCode));
    if (as !== "removed") number += 1;
    spans = [];
  };
  const add = (text: string, as: Span["as"]) => {
    const [first = "", ...rest] = text.split("\n");
    spans.push({ text: first, as });
    for (const each of rest) {
      end(as);
      spans.push({ text: each, as });
    }
  };
  for (const { kind, before, after } of parts) {
    if (kind === "same") add(after, "same");
    else {
      add(before, "removed");
      add(after, "added");
    }
  }
  end("same");
  return lines;
}

/** Without the marks of statements. A comparison can cut one in two, so each side is read as it was. */
function withoutMarkers(spans: readonly Span[]): Span[] {
  const drop = spans.map(() => new Set<number>());
  for (const side of ["removed", "added"] as const) {
    const places = spans.flatMap(({ text, as }, span) => (as === "same" || as === side ? text.split("").map((_, at) => ({ span, at })) : []));
    const line = spans.map(({ text, as }) => (as === "same" || as === side ? text : "")).join("");
    for (const { index, 0: marker } of line.matchAll(MARKER)) for (const { span, at } of places.slice(index, index + marker.length)) drop[span]!.add(at);
  }
  return spans.map(({ text, as }, span) => ({ as, text: text.split("").filter((_, at) => !drop[span]!.has(at)).join("") }));
}

/** A line that was replaced as a whole reads better as two, and so does every line of a program. */
function apart(spans: Span[], number: number, isCode: boolean): Line[] {
  const isChanged = spans.some(({ as }) => as !== "same");
  const kept = spans.filter(({ as, text }) => as === "same" && /\p{L}|\p{N}/u.test(text));
  const [removed, added] = (["removed", "added"] as const).map((kind) => spans.filter(({ as }) => as === kind));
  if ((kept.length > 0 && !isCode) || !removed?.length || !added?.length) return [{ spans, number, isChanged }];
  // What both share stands in both.
  return (["removed", "added"] as const).map((kind) => ({
    spans: spans.filter(({ as }) => as === kind || as === "same").map(({ text }) => ({ text, as: kind })),
    number,
    isChanged,
  }));
}

/** The changed lines, in a program with the line before and after each, so that the place is recognised. */
export function changedIn(lines: readonly Line[], isCode: boolean): Line[] {
  if (!isCode) return lines.filter(({ isChanged }) => isChanged);
  const isBeside = ({ number }: Line, other: Line | undefined) => other?.isChanged === true && Math.abs(other.number - number) <= 1;
  return lines.filter((line, index) => line.isChanged || isBeside(line, lines[index - 1]) || isBeside(line, lines[index + 1]));
}

const hasWords = ({ text }: Span) => /[\p{L}\p{N}]/u.test(text);

/** All its words are gone, or all are new, whatever marks it shares with the line before. */
export function onlyOf({ spans, isChanged }: Line): "removed" | "added" | undefined {
  const words = spans.filter(hasWords);
  return isChanged && words.length > 0 ? (["removed", "added"] as const).find((kind) => words.every(({ as }) => as === kind)) : undefined;
}

/** How many lines changed, where one that took the place of another is one, and of how many. */
export function sizeOf(lines: readonly Line[]): { changed: number; total: number } {
  const places = new Map<number, { gone: number; there: number }>();
  for (const line of lines.filter(({ isChanged }) => isChanged)) {
    const place = places.get(line.number) ?? { gone: 0, there: 0 };
    place[onlyOf(line) === "removed" ? "gone" : "there"] += 1;
    places.set(line.number, place);
  }
  const changed = [...places.values()].reduce((sum, { gone, there }) => sum + Math.max(gone, there), 0);
  return { changed, total: changed + lines.filter(({ isChanged }) => !isChanged).length };
}

/** The words of a line without what is only there for programs: marks of headings, lists, links, emphasis and tables. */
export function readable(spans: readonly Span[]): Span[] {
  const isTable = spans[0]?.text.startsWith("|");
  let isStart = true;
  return spans.map(({ text, as }) => {
    let words = text.replaceAll(/\*\*|__/g, "").replaceAll(/!?\[([^\]]*)\]\([^)]*\)/g, "$1");
    if (isStart) words = words.replace(isTable ? /^\|\s*/ : /^\s*(#+|>|[-*+])\s/, "");
    if (words !== "" || isTable) isStart = false;
    return { as, text: isTable ? words.replaceAll(/\s*\|\s*/g, "\u2003") : words };
  });
}
