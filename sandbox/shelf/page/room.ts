// Room for words in a drawing: they keep clear of each other, and what finds no place is left out.
import { make } from './dom.ts';

export interface Line {
  text: string;
  size?: number;
  weight?: number;
  italic?: boolean;
}

export interface Placed {
  x: number;
  y: number;
  anchor: 'start' | 'middle' | 'end';
  lines: Line[];
  /** The far end of a line to the point, where the words stand too far away from it. */
  lead?: number;
}

type Box = readonly [left: number, top: number, right: number, bottom: number];
type Corner = readonly [left: number, top: number, anchor: Placed['anchor']];

const LINE = 17;
const SIZE = 15;
const MARGIN = 2;

// Chinese, Japanese and Korean signs and small pictures are twice as wide as a letter.
const WIDE = /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60]|\p{Extended_Pictographic}/gu;

/** About how many pixels a text takes in a line. */
export const wideOf = (text: string, size: number): number =>
  (text.length + (text.match(WIDE)?.length ?? 0) * 1.15) * size * 0.47;

const width = (lines: Line[]): number =>
  Math.max(...lines.map(({ text, size = SIZE }) => wideOf(text, size))) + 6;

export class Room {
  readonly #taken: Box[] = [];
  readonly #width: number;
  readonly #height: number;

  constructor(width: number, height: number) {
    this.#width = width;
    this.#height = height;
  }

  #holds([left, top, right, bottom]: Box): boolean {
    return left >= MARGIN && top >= MARGIN && right <= this.#width - MARGIN &&
      bottom <= this.#height - MARGIN;
  }

  #isFree(box: Box): boolean {
    const [left, top, right, bottom] = box;
    return this.#holds(box) &&
      !this.#taken.some(([l, t, r, b]) => left < r && right > l && top < b && bottom > t);
  }

  /** Takes a rectangle, if nothing stands there. */
  take(box: Box): boolean {
    if (!this.#isFree(box)) return false;
    this.#taken.push(box);
    return true;
  }

  /** Keeps words away from a round mark, whatever stands there already. */
  block(x: number, y: number, radius: number): void {
    this.#taken.push([x - radius, y - radius, x + radius, y + radius]);
  }

  /** A place beside a round mark. Words that `must` stand go further out, then over others. */
  beside(x: number, y: number, radius: number, said: Line[], must: boolean): Placed | null {
    const lines = this.#shortened(said);
    const wide = width(lines);
    const tall = lines.length * LINE;
    const [above, below, near] = [y - radius - tall, y + radius, radius * 0.7 + 3];
    const corners: Corner[] = [
      [x + radius + 5, y - tall / 2, 'start'],
      [x - radius - 5 - wide, y - tall / 2, 'end'],
      [x - wide / 2, above - 2, 'middle'],
      [x - wide / 2, below + 3, 'middle'],
      [x + near, above, 'start'],
      [x + near, below, 'start'],
      [x - near - wide, above, 'end'],
      [x - near - wide, below, 'end'],
    ];
    if (must) {
      const left = this.#within(x - wide / 2, wide);
      for (const far of [2, 3.5, 5]) {
        corners.push([left, y - radius - tall * far, 'middle']);
        corners.push([left, below + tall * far, 'middle']);
      }
    }
    const placed = this.#first(corners, lines, must);
    if (!placed) return lines.length > 1 ? this.beside(x, y, radius, lines.slice(0, 1), must) : null;
    const top = placed.y;
    if (top > below + 10) return { ...placed, lead: top };
    return top + tall < y - radius - 10 ? { ...placed, lead: top + tall } : placed;
  }

  /** A place on a point, or close to it. Without room for all lines, the last one stands alone. */
  on(x: number, y: number, said: Line[], must: boolean): Placed | null {
    const lines = this.#shortened(said);
    const [wide, tall] = [width(lines), lines.length * LINE];
    const left = must ? this.#within(x - wide / 2, wide) : x - wide / 2;
    const corners: Corner[] = [
      [left, y - tall / 2, 'middle'],
      [left, y - tall / 2 - LINE, 'middle'],
      [left, y - tall / 2 + LINE, 'middle'],
    ];
    return this.#first(corners, lines, must) ??
      (lines.length > 1 ? this.on(x, y, lines.slice(-1), must) : null);
  }

  /** Moved so that nothing of it is cut off at the sides. */
  #within(left: number, wide: number): number {
    return Math.max(MARGIN, Math.min(left, this.#width - MARGIN - wide));
  }

  /** Cuts words that are wider than the drawing. The list beside it has all of them. */
  #shortened(lines: Line[]): Line[] {
    return lines.map((line) => {
      const signs = [...line.text];
      while (signs.length > 1 && width([{ ...line, text: `${signs.join('')}…` }]) > this.#width - 2 * MARGIN) signs.pop();
      return signs.length < [...line.text].length ? { ...line, text: `${signs.join('').trimEnd()}…` } : line;
    });
  }

  #first(corners: Corner[], lines: Line[], must: boolean): Placed | null {
    const [wide, tall] = [width(lines), lines.length * LINE];
    const box = ([left, top]: Corner): Box => [left, top, left + wide, top + tall];
    const corner = corners.find((each) => this.#isFree(box(each))) ??
      (must ? corners.find((each) => this.#holds(box(each))) ?? corners[0] : undefined);
    if (!corner) return null;
    this.#taken.push(box(corner));
    const [left, y, anchor] = corner;
    return { x: left + { start: 0, middle: wide / 2, end: wide }[anchor], y, anchor, lines };
  }
}

/** The words where the room had a place for them. */
export function written(placed: Placed | null, from: readonly [x: number, y: number]): SVGElement[] {
  if (!placed) return [];
  const words = placed.lines.map(({ text, size = SIZE, weight = 500, italic }, index) =>
    make('text', {
      x: placed.x,
      y: placed.y + 13 + index * LINE,
      'text-anchor': placed.anchor,
      class: 'dobby-halo',
      style: `font-size:${size}px;font-weight:${weight};pointer-events:none` +
        (italic ? ';font-style:italic' : ''),
    }, text));
  if (placed.lead === undefined) return words;
  const lead = { d: `M${from[0]} ${from[1]}V${placed.lead}`, class: 'dobby-lead' };
  return [make('path', lead), ...words];
}
