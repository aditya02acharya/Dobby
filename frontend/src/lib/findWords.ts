// Finds words in a text although spacing, quotation marks, citation markers and Markdown differ.
// Reviewers and people quote what they read, not the characters that are stored.

export interface TextRange {
  from: number;
  to: number;
}

const LEFT_OUT = /\[\^c\d+\]|[*_`#|>\\]+/y;
const SPACE = /\s+/y;
const alike: Record<string, string> = { "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "−": "-" };

interface Plain {
  text: string;
  /** Where each character of `text` is in the original. */
  at: number[];
}

function plain(original: string): Plain {
  let text = "";
  const at: number[] = [];
  let spaced = false; // asking the growing text itself would copy it at every space
  let index = 0;
  while (index < original.length) {
    LEFT_OUT.lastIndex = SPACE.lastIndex = index;
    const left = LEFT_OUT.exec(original);
    if (left) {
      index += left[0].length;
      continue;
    }
    const space = SPACE.exec(original);
    if (space) {
      if (!spaced) {
        text += " ";
        at.push(index);
      }
      spaced = true;
      index += space[0].length;
      continue;
    }
    const character = original[index]!;
    text += alike[character] ?? oneLower(character);
    at.push(index);
    spaced = false;
    index += 1;
  }
  return { text, at };
}

/** A few letters become two in lower case, which would shift every place after them. */
function oneLower(character: string): string {
  const lower = character.toLowerCase();
  return lower.length === 1 ? lower : character;
}

const IN_A_WORD = /[\p{L}\p{N}]/u;

/**
 * What somebody selected on the page, as the file has it: each paragraph, item or row on a line of
 * its own, with its Markdown, and with half selected words made whole. Null when one is not there.
 */
export function asWritten(original: string, selected: string): string | null {
  const find = searchable(original);
  const found = selected.split(/\n+/).filter((line) => IN_A_WORD.test(line)).map(find);
  if (found.length === 0 || found.includes(null)) return null;
  return found.map((range) => wholeWords(original, range!)).join("\n");
}

function wholeWords(text: string, { from, to }: TextRange): string {
  const joined = (at: number) => at > 0 && at < text.length && IN_A_WORD.test(text[at - 1]!) && IN_A_WORD.test(text[at]!);
  while (joined(from)) from -= 1;
  while (joined(to)) to += 1;
  return text.slice(from, to);
}

/** Prepares a text once, for looking up many quotations in it. */
export function searchable(original: string): (words: string) => TextRange | null {
  const { text, at } = plain(original);
  return (words) => {
    const wanted = plain(words).text.trim();
    if (!/[\p{L}\p{N}]/u.test(wanted)) return null;
    const start = text.indexOf(wanted);
    if (start < 0) return null;
    return { from: at[start]!, to: at[start + wanted.length - 1]! + 1 };
  };
}
