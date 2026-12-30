// The lines of a blank brief, one requirement to a line, and what the keyboard does to them.
// Everything here is a pure function, so that the rules can be read and tested apart from the page.

export interface Line {
  /** Stays with the line when others come and go. */
  id: number;
  text: string;
}

/** Where the caret goes after a change. */
export interface Caret {
  line: number;
  at: number;
}

export interface Written {
  lines: Line[];
  caret: Caret;
}

/** A sheet always shows this many lines, so that it looks like something to write on. */
export const FEWEST = 3;

const nextId = (lines: readonly Line[]) => Math.max(0, ...lines.map((line) => line.id)) + 1;

/** Adds empty lines at the end, or takes them away, so that the sheet has no more than it needs. */
function ruled(lines: readonly Line[], keep: number): Line[] {
  const all = [...lines];
  while (all.length > FEWEST && all.at(-1)!.text === "" && all.at(-1)!.id !== keep) all.pop();
  while (all.length < FEWEST) all.push({ id: nextId(all), text: "" });
  return all;
}

export function linesOf(request: string): Line[] {
  const texts = request.split("\n").map((text) => text.trim()).filter(Boolean);
  return ruled(texts.map((text, index) => ({ id: index + 1, text })), -1);
}

/** What is sent: the written lines, without the empty ones. */
export function requestOf(lines: readonly Line[]): string {
  return lines.map((line) => line.text.trim()).filter(Boolean).join("\n");
}

export function countWritten(lines: readonly Line[]): number {
  return lines.filter((line) => line.text.trim() !== "").length;
}

export function write(lines: readonly Line[], id: number, text: string): Line[] {
  return lines.map((line) => (line.id === id ? { ...line, text } : line));
}

/** Enter: what is after the caret goes to the next line. An empty line below is used, not pushed down. */
export function breakLine(lines: readonly Line[], id: number, from: number, to = from): Written {
  const index = lines.findIndex((line) => line.id === id);
  const { text } = lines[index]!;
  const [before, after] = [text.slice(0, from).trimEnd(), text.slice(to).trimStart()];
  const below = lines[index + 1];
  if (text.trim() === "") return { lines: [...lines], caret: { line: id, at: 0 } };
  if (below?.text === "" && after === "") return { lines: write(lines, id, before), caret: { line: below.id, at: 0 } };
  const added = { id: nextId(lines), text: after };
  const all = [...lines.slice(0, index), { id, text: before }, added, ...lines.slice(index + 1)];
  return { lines: ruled(all, added.id), caret: { line: added.id, at: 0 } };
}

/** Backspace at the start: the line joins the one above. Null when there is none. */
export function joinAbove(lines: readonly Line[], id: number): Written | null {
  const index = lines.findIndex((line) => line.id === id);
  const above = lines[index - 1];
  if (!above) return null;
  const { text } = lines[index]!;
  const joined = [above.text.trimEnd(), text.trimStart()].filter(Boolean).join(" ");
  const at = text ? joined.length - text.trimStart().length : joined.length;
  const all = [...lines.slice(0, index - 1), { id: above.id, text: joined }, ...lines.slice(index + 1)];
  return { lines: ruled(all, above.id), caret: { line: above.id, at } };
}

const MARKER = /^\s*(?:[-*\u2022\u2013]\s+|\(?\d{1,3}[.)]\s+|\[[ x]?\]\s+)+/i;

/** Pasting a list writes one requirement to a line. Null for a single line, which the browser pastes itself. */
export function pasteInto(lines: readonly Line[], id: number, from: number, to: number, pasted: string): Written | null {
  const texts = pasted.split(/\r?\n/).map((text) => text.replace(MARKER, "").trim()).filter(Boolean);
  if (texts.length < 2) return null;
  const index = lines.findIndex((line) => line.id === id);
  const { text } = lines[index]!;
  const first = text.slice(0, from) + texts[0]!;
  const last = texts.at(-1)!;
  const start = nextId(lines);
  const added = texts.slice(1).map((each, offset) => ({ id: start + offset, text: each }));
  added.at(-1)!.text = last + text.slice(to);
  const all = [...lines.slice(0, index), { id, text: first }, ...added, ...lines.slice(index + 1)];
  return { lines: ruled(all, -1), caret: { line: added.at(-1)!.id, at: last.length } };
}
