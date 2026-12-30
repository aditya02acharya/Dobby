import type { Action } from "@/api/contract";
import type { Stretch } from "@/lib/diff";
import { compareTexts } from "@/lib/diff";
import type { Content } from "./content";
import { readAttached, readContent } from "./content";

export interface Change {
  /** In reading order. The same number stands in the text. */
  number: number;
  /** Where it is: "Subject", "In the text", "Terms". */
  where: string;
  /** What changed, with a few words round it. */
  stretches: Stretch[];
  /** Says it in words when showing it would not explain it. */
  note?: string;
  /** It stands beside the content, among the terms, so there is no place in the text to go to. */
  beside?: true;
}

export interface Comparison {
  changes: Change[];
  /** Changes of the fields above the text, by the field's key. */
  byField: ReadonlyMap<string, Change>;
  /** Fields that the earlier version had and this one does not. */
  dropped: Content["fields"];
  /** The whole text, with the number of each change. */
  body: { stretch: Stretch; number?: number }[];
}

/** How an action differs from the one it replaces, from the server's record of the differences. */
export function compareActions(action: Action, replaced: Action | undefined): Comparison {
  const now = readContent(action);
  const earlier = action.changes.find((change) => change.field === "content");
  const before = earlier ? readContent({ tool: action.tool, preview: earlier.before, payload: replaced?.payload }) : now;
  const comparable = before.kind === now.kind;
  const changes: Change[] = [];
  const byField = new Map<string, Change>();
  const add = (change: Omit<Change, "number">): Change => {
    const numbered = { ...change, number: changes.length + 1 };
    changes.push(numbered);
    return numbered;
  };

  const filesDiffer = action.changes.some((change) => change.field === "attachments");
  const old = new Map(before.fields.map((field) => [field.key, field.value]));
  for (const field of comparable ? now.fields : []) {
    const was = old.get(field.key) ?? "";
    if (was !== field.value) {
      byField.set(field.key, add({ where: field.label, stretches: fieldStretches(field.key, was, field.value) }));
    } else if (field.key === "attached" && filesDiffer) {
      const note = "What is in the file has changed. Its name and size are the same.";
      byField.set(field.key, add({ where: field.label, stretches: [], note }));
    }
  }
  const kept = new Set(now.fields.map((field) => field.key));
  const dropped = comparable ? before.fields.filter((field) => !kept.has(field.key)) : [];
  for (const field of dropped) {
    byField.set(field.key, add({ where: field.label, stretches: [{ before: field.value, after: "", changed: true }] }));
  }

  const whole = comparable ? compareTexts(before.body, now.body) : [{ before: now.body, after: now.body, changed: false }];
  const body = whole.map((stretch, index) =>
    stretch.changed ? { stretch, number: add({ where: "In the text", stretches: withContext(whole, index) }).number } : { stretch },
  );
  if (!comparable && earlier) {
    add({ where: "Content", stretches: [{ before: earlier.before, after: earlier.after, changed: true }] });
  }

  // Addresses in an email are above the text already; what remains is agreed to, but is not part of it.
  const shown = new Set(["content", "attachments", ...(byField.has("to") || byField.has("address") ? ["destination"] : [])]);
  for (const change of action.changes.filter((each) => !shown.has(each.field))) {
    const where = { terms: "Terms", destination: "Destination" }[change.field] ?? change.field;
    byField.set(change.field, add({ where, stretches: compareTexts(change.before, change.after), beside: true }));
  }
  return { changes, byField, dropped, body };
}

/** Recipients and files are lists, so a member is added or taken away as a whole. */
function fieldStretches(key: string, before: string, after: string): Stretch[] {
  const separator = { to: ", ", cc: ", ", bcc: ", ", attached: "\n" }[key];
  if (separator === undefined) return compareTexts(before, after);
  const [old, now] = [before, after].map((list) => list.split(separator).filter(Boolean)) as [string[], string[]];
  const words = (item: string) => (key === "attached" ? fileWords(item) : item);
  const parts = [
    ...old.filter((item) => !now.includes(item)).map((item) => ({ before: words(item), after: "", changed: true })),
    ...now.map((item) => ({ before: old.includes(item) ? words(item) : "", after: words(item), changed: !old.includes(item) })),
  ];
  return parts.flatMap((part, index) =>
    index === 0 ? [part] : [{ before: separator, after: separator, changed: false }, part],
  );
}

function fileWords(line: string): string {
  const file = readAttached(line);
  return file ? `${file.name}, version ${file.version}` : line;
}

const WORDS_ROUND_A_CHANGE = 5;

/** Words that go on beyond what is shown say so, unless they end where their sentence does. */
const cut = (part: string, whole: string) => (part.trim() !== "" && part.length < whole.trimEnd().length && !/[.!?:]$/.test(part) ? `${part}…` : part);

function withContext(whole: readonly Stretch[], index: number): Stretch[] {
  const [before, after] = [whole[index - 1]?.after ?? "", whole[index + 1]?.after ?? ""];
  // Only words from the same line: a change begins where its sentence does.
  const [ahead, behind] = [before.slice(before.lastIndexOf("\n") + 1), after.split("\n")[0] ?? ""];
  const words = ahead.match(new RegExp(`(?:\\S+\\s*){0,${WORDS_ROUND_A_CHANGE}}$`))?.[0] ?? "";
  const lead = words.trim() !== "" && words.length < ahead.length && !/[.!?:]\s+$/.test(ahead.slice(0, -words.length)) ? `…${words}` : words;
  // Not past the end of the sentence: the first words of the next one explain nothing.
  const next = behind.match(new RegExp(`^(?:\\s*\\S+){0,${WORDS_ROUND_A_CHANGE}}`))?.[0] ?? "";
  const tail = cut(/^.*?[.!?](?=\s|$)/.exec(next)?.[0] ?? next, behind);
  return [
    { before: lead, after: lead, changed: false },
    whole[index]!,
    { before: tail, after: tail, changed: false },
  ].filter((stretch) => stretch.before !== "" || stretch.after !== "");
}
