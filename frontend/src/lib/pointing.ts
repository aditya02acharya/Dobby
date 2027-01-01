import type { PlaceInput } from "@/api/contract";

// What the page in a frame may say to the page around it. The page was written by a model and can send
// anything, so this reads a message as data. What it asks for is done by `leaving.ts`, after a press.

const LONGEST = 4_000;

/** An id, or the way down from one by elements and places, as our script writes it. No room for a sentence. */
const SELECTOR = /^(?:#(?:\\[0-9a-f]{1,6} ?|\\.|[^\s\\"'<>()[\]{},;:.#])+|[a-z][\w-]*)(?: > (?:[a-z][\w:\\-]*)?(?::nth-child\(\d+\))?)*$/i;

/** What the page may ask for, because the frame allows it nothing. `id` goes back with the answer. */
export type Wanted =
  | { kind: "claim"; numbers: number[] }
  | { kind: "go"; address: string }
  | { kind: "file"; name: string; bytes: ArrayBuffer }
  | { kind: "copy"; what: string | ArrayBuffer };

export type FromPage =
  | { kind: "pointed"; place: PlaceInput }
  | { kind: "failed"; text: string }
  | { kind: "escape" }
  | { kind: "opened" | "pressed"; key: string }
  | { kind: "height"; height: number | null }
  | { kind: "wants"; wanted: Wanted; id?: number };

export function readMessage(data: unknown): FromPage | null {
  if (typeof data !== "object" || data === null) return null;
  const message = data as Record<string, unknown>;
  const { dobby, kind, id } = message;
  if (dobby !== 1) return null;
  switch (kind) {
    case "escape": // the key was pressed inside the frame, where this page does not hear it
      return { kind };
    case "opened":
    case "pressed":
      return isText(message["key"], 100) ? { kind, key: message["key"] } : null;
    case "height":
      return readHeight(message["height"]);
    case "failed":
    case "pointed":
      return readWords(message);
  }
  const wanted = readWanted(message);
  return wanted && { kind: "wants", wanted, ...(typeof id === "number" && { id }) };
}

const isText = (value: unknown, most: number): value is string => typeof value === "string" && value !== "" && value.length <= most;

const LEAST_HEIGHT = 120;
const MOST_HEIGHT = 20_000;

/** Null for a page that fills whatever window it gets. */
function readHeight(height: unknown): FromPage | null {
  if (height === null) return { kind: "height", height };
  if (typeof height !== "number" || Number.isNaN(height)) return null;
  return { kind: "height", height: Math.min(MOST_HEIGHT, Math.max(LEAST_HEIGHT, height)) };
}

function readWanted({ kind, ids, address, name, bytes, text, picture }: Record<string, unknown>): Wanted | null {
  switch (kind) {
    case "claim": {
      if (!Array.isArray(ids) || ids.length > 100) return null;
      return { kind, numbers: ids.flatMap((id) => (typeof id === "string" && /^c\d{1,6}$/.test(id) ? Number(id.slice(1)) : [])) };
    }
    case "go":
      return typeof address === "string" ? { kind, address } : null;
    case "file":
      return typeof name === "string" && bytes instanceof ArrayBuffer ? { kind, name, bytes } : null;
    case "copy":
      if (picture instanceof ArrayBuffer) return { kind, what: picture };
      return typeof text === "string" ? { kind, what: text } : null;
    default:
      return null;
  }
}

function readWords(message: Record<string, unknown>): FromPage | null {
  let size: number;
  try {
    size = JSON.stringify(message).length;
  } catch {
    return null; // it refers to itself, or holds what is no data
  }
  if (size > LONGEST) return null;
  const { kind, selector, words, steps, text } = message;
  if (kind === "failed") return typeof text === "string" && text.trim() !== "" ? { kind, text: plain(text, 300) } : null;
  if (typeof selector !== "string" || selector.length > 1_000 || !SELECTOR.test(selector)) return null;
  return {
    kind: "pointed",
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

/** The page prints itself, without anything of the app around it. */
export const PRINT = { dobby: 1, kind: "print" } as const;

/** What becomes of something the page asked for. A claim is only answered when it is shown. */
export const answerTo = (kind: Wanted["kind"], id: number | undefined, done: boolean) => ({ dobby: 1, kind, id, done });
