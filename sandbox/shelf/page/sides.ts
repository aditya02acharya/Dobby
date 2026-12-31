// Words in a chart: beside a point, or on the side of nought that they speak of. Neither the line nor
// what stands there already runs through them.
import { wideOf } from './room.ts';

export type Point = readonly [x: number, y: number];
export type Box = readonly [left: number, top: number, right: number, bottom: number];

export interface Place {
  rows: string[];
  box: Box;
  x: number;
  anchor: 'start' | 'middle' | 'end';
}

export const ROW = 18; // pixels from one line of words to the next
const SIZE = 16;
const BESIDE = 13; // pixels from a point to its words
const LEAST = 0.15; // of the line: a smaller side has no room for words

const overlap = ([l, t, r, b]: Box, [left, top, right, bottom]: Box): boolean =>
  l < right && r > left && t < bottom && b > top;

/** Whether a line that goes from left to right runs through a box. */
export function crosses(line: readonly Point[], [left, top, right, bottom]: Box): boolean {
  return line.slice(1).some(([x, y], index) => {
    const [a, b] = line[index] ?? [x, y];
    const [from, to] = [Math.max(a, left), Math.min(x, right)];
    if (from > to) return false;
    const [one, other] = [from, to].map((at) => b + ((y - b) * (at - a)) / (x - a)) as [number, number];
    return Math.min(one, other) < bottom && Math.max(one, other) > top;
  });
}

/** Every place, the best one first: at an end of the chart where it is so, or in the middle of a side
 *  that reaches none, by nought or beyond the line. */
function possiblePlaces(side: Point[], line: Point[], words: string, below: 1 | -1, nought: number): Place[] {
  const [first, last] = [side[0]?.[0] ?? 0, side.at(-1)?.[0] ?? 0];
  const [start, end] = [line[0]?.[0] ?? 0, line.at(-1)?.[0] ?? 0];
  const spots = [
    ...(first === start ? [{ x: start + 8, anchor: 'start', share: 0 }] as const : []),
    ...(last === end ? [{ x: end - 8, anchor: 'end', share: 1 }] as const : []),
  ];
  const inside = spots.length ? spots : [{ x: (first + last) / 2, anchor: 'middle', share: 0.5 }] as const;
  const peak = side.reduce((most, [, y]) => (below * (y - most) > 0 ? y : most), nought);
  const cut = words.lastIndexOf(' ');
  const setIn = cut > 0 ? [[words], [words.slice(0, cut), words.slice(cut + 1)]] : [[words]];
  return [nought, ...(spots.length ? [] : [peak])].flatMap((from) => setIn.flatMap((rows) => inside.map((spot) => {
    const wide = Math.max(...rows.map((row) => wideOf(row, SIZE))) + 8; // bold letters are wider
    const left = spot.x - wide * spot.share;
    const top = below > 0 ? from + 10 : from - 8 - ROW * rows.length;
    const box: Box = [left, top, left + wide, top + ROW * rows.length];
    return { rows, box, x: spot.x, anchor: spot.anchor };
  })));
}

/** The place for the words of one side of a line in pixels, if there is one between `top` and `foot`. */
export function placeForSide(
  line: Point[], words: string, below: 1 | -1, nought: number,
  [top, foot]: readonly [number, number], taken: readonly Box[],
): Place | undefined {
  const side = line.filter(([, y]) => (y - nought) * below > 0);
  if (!words || side.length < line.length * LEAST) return undefined;
  return possiblePlaces(side, line, words, below, nought).find(({ box }) =>
    box[1] > top - 12 && box[3] < foot && !crosses(line, box) && !taken.some((other) => overlap(box, other)));
}

/** The places for words beside a point and inside of `within`: all of them, and those that keep clear
 *  of the line and of what is taken. */
export function placesBeside(
  [x, y]: Point, words: string, line: readonly Point[], [start, top, end, foot]: Box, taken: readonly Box[],
): { all: Place[]; clear: Place[] } {
  const wide = wideOf(words, SIZE) + 8; // bold letters are wider
  const sides = [{ anchor: 'start', at: x + BESIDE, share: 0 }, { anchor: 'end', at: x - BESIDE, share: 1 }] as const;
  const all = (x > (start + end) / 2 ? sides.toReversed() : sides).flatMap(({ anchor, at, share }) =>
    [y - 8 - ROW, y + 8].map((high): Place => {
      const left = at - wide * share;
      return { rows: [words], box: [left, high, left + wide, high + ROW], x: at, anchor };
    })).filter(({ box }) => box[0] >= start && box[1] >= top && box[2] <= end && box[3] <= foot);
  const clear = all.filter(({ box }) => !crosses(line, box) && !taken.some((other) => overlap(box, other)));
  return { all, clear };
}
