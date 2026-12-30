import type { ChangedFile } from "@/api/contract";
import type { Stretch } from "./diff";
import { compareTexts } from "./diff";

/** A passage of a document that is no longer as it was. */
export interface ChangedPassage {
  /** The heading or slide it stands under. */
  under: string;
  stretches: Stretch[];
}

const HEADING = /^#{1,6}\s+/;
/** A slide that moved is no change of it. */
const COUNTED = /^Slide \d+(?:: )?/gm;
/** The numbers of statements are Dobby's, and no words of the document. */
const MARKS = /\[\^c\d+\]/g;

/**
 * The changed passages of a file, from its lines before and after. What was replaced and what took its
 * place come one after the other, and are compared word by word.
 */
export function changedPassages(lines: ChangedFile["lines"]): ChangedPassage[] {
  const passages: ChangedPassage[] = [];
  let under = "";
  let next = "";
  let row = 0;
  let before: string[] = [];
  let after: string[] = [];
  const close = () => {
    const [old, now] = [before.join("\n").trim(), after.join("\n").trim()];
    // An empty line, or a number that only Dobby's own marks changed, is no change to read about.
    if (old.replaceAll(COUNTED, "") !== now.replaceAll(COUNTED, "")) passages.push({ under, stretches: compareTexts(old, now) });
    [under, before, after] = [next, [], []];
  };
  for (const { kind, text, after: at } of lines) {
    // Of a long document only what is near a change is here. The heading above it is not known then.
    if (kind === "same" && at !== null && at !== row + 1) {
      close();
      under = next = "";
    }
    row = at ?? row;
    const words = text.replaceAll(MARKS, "");
    const plain = words.replace(HEADING, "");
    if (kind === "same") close();
    if (plain !== words && kind !== "removed") next = plain;
    if (kind === "removed") before.push(plain);
    else if (kind === "added") after.push(plain);
    else under = next;
  }
  close();
  return passages;
}
