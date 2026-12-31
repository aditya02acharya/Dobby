import type { Ask, Digest, JobDetail, ReadyAnswer, Spot } from "@/api/contract";
import type { JobSearch } from "@/app/search";
import type { SpotLook } from "@/components/ManuscriptSpots";
import { marks, originalOf } from "../sheet/shape";

// From a place in the digest to where it stands in a file, and how it is drawn there.

/** A place with a name of its own on the page: `data-spot~="ask0.1"`. */
export interface Place {
  key: string;
  spot: Spot;
}

const askKey = (ask: number, spot: number) => `ask${ask}.${spot}`;
export const todoKey = (entry: number, spot: number) => `todo${entry}.${spot}`;
const lookKey = (at: number) => `look${at}`;

/** Every place that the digest names. */
const allPlaces = (digest: Digest): Place[] => [
  ...digest.asks.flatMap(({ spots }, ask) => spots.map((spot, at) => ({ key: askKey(ask, at), spot }))),
  ...digest.still_to_do.flatMap(({ spots }, entry) => spots.map((spot, at) => ({ key: todoKey(entry, at), spot }))),
  ...digest.look_at.flatMap(({ spot }, at) => (spot ? [{ key: lookKey(at), spot }] : [])),
];

/**
 * Whether code can bring somebody there. What takes steps first, is part of a picture, or stands in
 * a version or a file that is no longer there, is only told in words.
 */
export function isFindable({ deliverables }: Pick<JobDetail, "deliverables">, spot: Spot): boolean {
  const file = deliverables.find(({ id }) => id === spot.deliverable_id);
  if (!file || originalOf(file, deliverables) || file.current_version !== spot.version || spot.steps.length > 0) return false;
  // The only file is on the page already, and nobody can mark a part of a picture.
  if (spot.kind === "file" && spot.path === "" && (deliverables.length === 1 || spot.part !== "")) return false;
  return marks(file, spot);
}

/** The place in words, where nothing can be marked. */
export function placeWords({ part, words, steps }: Spot): string {
  const name = part || words;
  const way = steps.join(", ");
  return name && way ? `${name}. To get there: ${way}` : name || way;
}

/** Those in one version of a file. Each sheet marks the kinds that it can draw. */
export const placesIn = (digest: Digest, { deliverable_id: file, version }: { deliverable_id: string; version: number }): Place[] =>
  allPlaces(digest).filter(({ spot }) => spot.deliverable_id === file && spot.version === version && spot.steps.length === 0);

export interface Attended {
  /** The open question. */
  at: Ask | null;
  /** The answer that somebody points at. */
  pointed: ReadyAnswer | null;
  /** The place that somebody asked to be brought to. */
  went: string | null;
}

/** How each place looks now: the open question lit, a fault in red, what an answer would do in blue and what was chosen in ink. */
export function looksOf(digest: Digest, { at, pointed, went }: Attended): ReadonlyMap<string, SpotLook> {
  const looks = new Map<string, SpotLook>();
  digest.asks.forEach((ask, index) => {
    const chosen = ask.given?.answer ?? null;
    // Once a round has begun with it, the work itself says what became of an answer.
    const isWaiting = ask.given?.command_id === null && chosen !== null;
    const drawn = isWaiting ? ask.answers[chosen] : ask.given === null && ask === at ? pointed : null;
    ask.spots.forEach((_, spot) => {
      const key = askKey(index, spot);
      const shows = drawn?.shows.find((each) => each.spot === spot);
      looks.set(key, { lit: ask === at || key === went, ...(shows && { becomes: shows.becomes, adds: shows.adds, ink: ask.given !== null }) });
    });
  });
  digest.still_to_do.forEach(({ spots, note, unchecked }, entry) =>
    spots.forEach(({ deliverable_id: file }, spot) => {
      const key = todoKey(entry, spot);
      // Once in each file, where the fault first stands.
      const isFirst = spots.findIndex((each) => each.deliverable_id === file) === spot;
      looks.set(key, { wrong: !unchecked, lit: key === went, ...(isFirst && note && { note, by: "check" }) });
    }),
  );
  digest.look_at.forEach(({ note }, index) => looks.set(lookKey(index), { lit: lookKey(index) === went, ...(note && { note, by: "dobby" }) }));
  return looks;
}

/** What to open so that a place is on the page. The sheet of a workbook follows from the cell. */
export const addressOf = ({ deliverable_id: deliverable, kind, start, path }: Spot): JobSearch => ({
  deliverable,
  choice: undefined,
  version: undefined,
  compare: undefined,
  // A repaired file opens at what was changed in it, where its lines have no numbers of their own,
  // and a document as its text, which has no pages.
  view: kind === "lines" ? "code" : kind === "page" ? "pages" : undefined,
  page: kind === "page" ? (start ?? undefined) : undefined,
  file: path || undefined,
  claim: undefined,
  check: undefined,
  clause: undefined,
  why: undefined,
  panel: undefined,
});

const PATIENCE_MS = 3_000;

/** Brings a place into view once it is drawn, for the file may have to be read first. Returns what stops the wait. */
export function bringIntoView(key: string): () => void {
  const find = () => {
    const place = document.querySelector(`[data-spot~="${key}"]`);
    place?.scrollIntoView({ block: "center", inline: "nearest" });
    return place !== null;
  };
  if (find()) return () => undefined;
  const watching = new MutationObserver(() => find() && stop());
  const timer = setTimeout(() => stop(), PATIENCE_MS);
  const stop = () => {
    watching.disconnect();
    clearTimeout(timer);
  };
  watching.observe(document.body, { childList: true, subtree: true });
  return stop;
}
