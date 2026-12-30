import type { PlaceInput } from "@/api/contract";

// What the page in a frame may say to the page around it. The page was written by a model and can send
// anything, so this reads a message as data: it ends as words in a field that a person sends, or nowhere.

const LONGEST = 4_000;

/** An id, or the way down from one by elements and places, as our script writes it. No room for a sentence. */
const SELECTOR = /^(?:#(?:\\[0-9a-f]{1,6} ?|\\.|[^\s\\"'<>()[\]{},;:.#])+|[a-z][\w-]*)(?: > (?:[a-z][\w:\\-]*)?(?::nth-child\(\d+\))?)*$/i;

export type FromPage = { kind: "pointed"; place: PlaceInput } | { kind: "failed"; text: string } | { kind: "escape" };

export function readMessage(data: unknown): FromPage | null {
  if (typeof data !== "object" || data === null) return null;
  let size: number;
  try {
    size = JSON.stringify(data).length;
  } catch {
    return null; // it refers to itself, or holds what is no data
  }
  if (size > LONGEST) return null;
  const { dobby, kind, selector, words, steps, text } = data as Record<string, unknown>;
  if (dobby !== 1) return null;
  if (kind === "escape") return { kind }; // the key was pressed inside the frame, where this page does not hear it
  if (kind === "failed") return typeof text === "string" && text.trim() !== "" ? { kind, text: plain(text, 300) } : null;
  if (kind !== "pointed" || typeof selector !== "string" || selector.length > 1_000 || !SELECTOR.test(selector)) return null;
  return {
    kind,
    place: {
      kind: "element",
      selector,
      words: typeof words === "string" ? plain(words, 500) : "",
      steps: Array.isArray(steps) ? steps.filter((step) => typeof step === "string").slice(-20).map((step) => plain(step, 200)) : [],
    },
  };
}

/** On one line, and no longer than there is room for. */
const plain = (text: string, most: number): string => text.replaceAll(/\s+/g, " ").trim().slice(0, most);

/** What the page around the frame tells it: whether a person is pointing, and where they have pointed. */
export const toPage = (on: boolean, places: readonly PlaceInput[]) => ({
  dobby: 1,
  kind: "point",
  on,
  pins: places.flatMap(({ selector }) => (selector ? [selector] : [])),
});
