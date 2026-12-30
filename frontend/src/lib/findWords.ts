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
      if (!text.endsWith(" ")) {
        text += " ";
        at.push(index);
      }
      index += space[0].length;
      continue;
    }
    const character = original[index]!;
    text += alike[character] ?? oneLower(character);
    at.push(index);
    index += 1;
  }
  return { text, at };
}

/** A few letters become two in lower case, which would shift every place after them. */
function oneLower(character: string): string {
  const lower = character.toLowerCase();
  return lower.length === 1 ? lower : character;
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
