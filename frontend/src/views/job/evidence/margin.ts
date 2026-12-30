import type { RefCallback } from "react";
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Point } from "@/components/Leader";
import { placeNotes } from "@/lib/margin";

/** Where a note's passage is, in pixels from the top of the margin. A claim can be cited in several places. */
export type Anchors = ReadonlyMap<string, readonly number[]>;

export interface Reach {
  /** Notes with a passage on the screen, and how far down the margin the first such passage is. */
  near: readonly { id: string; anchor: number }[];
  /** Notes whose passages have all scrolled away, above and below. */
  earlier: readonly string[];
  later: readonly string[];
}

/** Sorts notes by whether their passages are between `top` and `bottom`. `ids` are in the order of the text. */
export function reachOf(ids: readonly string[], anchors: Anchors, top: number, bottom: number): Reach {
  const near: { id: string; anchor: number }[] = [];
  const earlier: string[] = [];
  const later: string[] = [];
  for (const id of ids) {
    const places = anchors.get(id);
    if (!places?.length) continue;
    const anchor = places.find((place) => place >= top && place <= bottom);
    if (anchor !== undefined) near.push({ id, anchor });
    else if (places[0]! < top) earlier.push(id);
    else later.push(id);
  }
  return { near: near.toSorted((a, b) => a.anchor - b.anchor), earlier, later };
}

const NOWHERE: Reach = { near: [], earlier: [], later: [] };
const keyOf = ({ near, earlier, later }: Reach) =>
  `${near.map(({ id, anchor }) => `${id}@${anchor}`).join()}|${earlier.length}|${later.length}`;

export interface MarginOptions {
  /** Holds the passages: numbers of claims as `[data-claim]`, anything else as `[data-note]`. */
  sheet: HTMLElement | null;
  /** What scrolls. */
  bench: HTMLElement | null;
  /** Every note there could be, in the order of the text. */
  ids: readonly string[];
  current: string | null;
  /** False where notes are only a list. Then nothing is measured. */
  enabled: boolean;
  /** On a phone the page scrolls, and not the bench. */
  pageScrolls: boolean;
}

export interface Margin {
  rail: RefCallback<HTMLElement>;
  /** For each note that is drawn: the element to place. Its parent is given `--level`, how far down it belongs. */
  place: (id: string) => RefCallback<HTMLElement>;
  reach: Reach;
  /** The line from the edge of the sheet to the current note, while its passage is on the screen. */
  leader: { from: Point; to: Point } | null;
  /** Brings the passage of a note onto the screen, unless it is there. */
  scrollTo: (id: string) => void;
}

/** The bar with the tabs stays at the top of the bench. */
const BAR = 48;
/** A passage this close to an edge still counts as on the screen. */
const SLACK = 4;
/** A note's first line sits level with the passage when the note starts this far above it. */
const RISE = 20;
const GAP = 14;

/**
 * Puts each note level with its passage. Everything is measured, because text reflows with the
 * window, the font and the person's zoom. Notes are inside what scrolls, so scrolling moves them
 * without any work here; only which of them are drawn depends on where the reader is.
 */
export function useMargin({ sheet, bench, ids, current, enabled, pageScrolls }: MarginOptions): Margin {
  const [rail, setRail] = useState<HTMLElement | null>(null);
  const [anchors, setAnchors] = useState<Anchors>(new Map());
  const [reach, setReach] = useState<Reach>(NOWHERE);
  const [leader, setLeader] = useState<Margin["leader"]>(null);
  const [resized, setResized] = useState(0);
  const notes = useRef(new Map<string, HTMLElement>());

  // --- Where the passages are ---
  useLayoutEffect(() => {
    if (!enabled || !sheet || !rail) return undefined;
    const measure = () => setAnchors(measured(sheet, rail));
    measure();
    const size = new ResizeObserver(measure);
    size.observe(sheet);
    // Marks appear and go when a version, a claim or the proof of a check does.
    const content = new MutationObserver(measure);
    content.observe(sheet, { childList: true, subtree: true });
    return () => {
      size.disconnect();
      content.disconnect();
    };
  }, [enabled, sheet, rail]);

  // --- Which of them can be seen ---
  useLayoutEffect(() => {
    if (!enabled || !bench || !rail) return undefined;
    let frame = 0;
    let known = "";
    const look = () => {
      frame = 0;
      const origin = rail.getBoundingClientRect().top;
      const window = bench.getBoundingClientRect();
      const next = reachOf(ids, anchors, window.top + BAR - origin + SLACK, window.bottom - origin - SLACK);
      if (keyOf(next) === known) return;
      known = keyOf(next);
      setReach(next);
    };
    const onScroll = () => {
      frame ||= requestAnimationFrame(look);
    };
    look();
    bench.addEventListener("scroll", onScroll, { passive: true });
    const size = new ResizeObserver(onScroll);
    size.observe(bench);
    return () => {
      cancelAnimationFrame(frame);
      bench.removeEventListener("scroll", onScroll);
      size.disconnect();
    };
  }, [enabled, bench, rail, ids, anchors]);

  // --- Where the notes go ---
  useLayoutEffect(() => {
    if (!enabled || !bench || !rail) return undefined;
    const near = new Map(reach.near.map(({ id, anchor }) => [id, anchor]));
    const drawn = ids.filter((id) => notes.current.has(id));
    const wanted = drawn
      .map((id) => ({
        id,
        anchor: Math.max(0, (near.get(id) ?? anchors.get(id)?.[0] ?? 0) - RISE),
        height: notes.current.get(id)!.offsetHeight,
      }))
      .toSorted((a, b) => a.anchor - b.anchor);
    // A pinned note whose passage has gone holds no place among the others.
    const tops = placeNotes(wanted.filter(({ id }) => near.has(id)), current, GAP);
    for (const { id, anchor } of wanted) notes.current.get(id)!.parentElement!.style.setProperty("--level", `${tops.get(id) ?? anchor}px`);

    const level = current === null ? undefined : near.get(current);
    const draw = () => {
      const note = current === null ? undefined : notes.current.get(current);
      coverOthers(note, drawn.map((id) => notes.current.get(id)));
      if (level === undefined || !note || !sheet) return setLeader(null);
      const { left, top } = rail.getBoundingClientRect();
      const edge = sheet.getBoundingClientRect().right - left;
      const to = note.getBoundingClientRect().top - top;
      setLeader((old) =>
        old?.from.y === level && old.from.x === edge && Math.abs(old.to.y - to) < 0.5 ? old : { from: { x: edge, y: level }, to: { x: 0, y: to } },
      );
    };
    // Notes slide to their places, and what they cover and where the line ends is only true on arrival.
    let frame = 0;
    const follow = () => {
      draw();
      frame = rail.getAnimations({ subtree: true }).length > 0 ? requestAnimationFrame(follow) : 0;
    };
    follow();
    // The current note sticks to the edge of the bench when it would leave it, and the line follows.
    bench.addEventListener("scroll", draw, { passive: true });
    const size = new ResizeObserver(() => {
      if (wanted.some(({ id, height }) => (notes.current.get(id)?.offsetHeight ?? height) !== height)) setResized((times) => times + 1);
    });
    for (const id of drawn) size.observe(notes.current.get(id)!, { box: "border-box" });
    return () => {
      cancelAnimationFrame(frame);
      bench.removeEventListener("scroll", draw);
      size.disconnect();
    };
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- a note that grew or shrank asks for another run
  }, [enabled, sheet, bench, rail, ids, anchors, reach, current, resized]);

  const place = useCallback(
    (id: string) => (element: HTMLElement | null) => {
      if (element) notes.current.set(id, element);
      else notes.current.delete(id);
    },
    [],
  );
  const scrollTo = useCallback(
    (id: string) => {
      const target = sheet?.querySelector<HTMLElement>(selectorOf(id));
      if (!target) return;
      const { top, bottom } = target.getBoundingClientRect();
      if (pageScrolls) {
        // A panel covers the lower part of a phone, so the passage goes near the top.
        scrollBy({ top: top - innerHeight * 0.22 });
      } else if (bench) {
        const window = bench.getBoundingClientRect();
        if (top > window.top + BAR && bottom < window.bottom) return;
        bench.scrollBy({ top: top - window.top - window.height * 0.3 });
      }
    },
    [sheet, bench, pageScrolls],
  );

  return useMemo(() => ({ rail: setRail, place, reach: enabled ? reach : NOWHERE, leader: enabled ? leader : null, scrollTo }), [place, reach, leader, enabled, scrollTo]);
}

/** Where the current note is held in view, those it would half cover are put away. */
function coverOthers(current: HTMLElement | undefined, all: readonly (HTMLElement | undefined)[]): void {
  const own = current?.getBoundingClientRect();
  current?.removeAttribute("data-covered"); // another one may have covered it a moment ago
  for (const note of all) {
    if (!note || note === current) continue;
    const { top, bottom } = note.getBoundingClientRect();
    note.toggleAttribute("data-covered", own !== undefined && top < own.bottom - 1 && bottom > own.top + 1);
  }
}

export const claimId = (number: number): string => `claim-${number}`;

function selectorOf(id: string): string {
  return id.startsWith("claim-") ? `sup[data-claim="${id.slice(6)}"]` : `[data-note="${CSS.escape(id)}"]`;
}

/** The number after the words is where a passage ends, and that is where its line starts from. */
function measured(sheet: HTMLElement, rail: HTMLElement): Anchors {
  const origin = rail.getBoundingClientRect().top;
  const anchors = new Map<string, number[]>();
  for (const element of sheet.querySelectorAll<HTMLElement>("sup[data-claim], [data-note]")) {
    const claim = element.dataset["claim"];
    const id = claim === undefined ? element.dataset["note"]! : claimId(Number(claim));
    const { top, height } = element.getBoundingClientRect();
    const level = Math.round(top - origin + (claim === undefined ? Math.min(height, 28) / 2 : height + 4));
    const places = anchors.get(id);
    if (places) places.push(level);
    else anchors.set(id, [level]);
  }
  return anchors;
}
