import { make } from '../dom.ts';
import { type Room, wideOf } from '../room.ts';
import { outline, type Point, type View } from './geometry.ts';

/** What a record of a district holds. Lines and areas are lists of points in metres. */
export interface Streets {
  /** How far the record goes from its middle, in metres. */
  half: number;
  /** Whose data it is. It stands on the map. */
  credit: string;
  places: Record<string, PlaceOnRecord>;
  names?: [name: string, from: Point, to: Point][];
  /** The names stand on whole streets, and not on pieces of them. */
  whole?: boolean | number;
  main?: Point[][];
  street?: Point[][];
  lane?: Point[][];
  path?: Point[][];
  green?: Point[][];
  house?: Point[][];
  water?: Point[][];
  sea?: Point[][];
}

export interface PlaceOnRecord {
  at?: Point | null;
  /** Only the area is known: how far around `at` it may be, in metres. */
  about?: number;
  /** The way on foot from the place `from`. */
  walk?: Point[];
}

const AREAS = [
  ['green', '--green'], ['house', '--house'], ['water', '--water'], ['sea', '--water'],
] as const;
const WAYS = [
  { kind: 'lane', wide: 5, colour: '--street' },
  { kind: 'street', wide: 8, colour: '--street' },
  { kind: 'main', wide: 13, colour: '--main' },
] as const;

export function drawStreets(g: SVGElement, ground: Streets, view: View): void {
  const lines = (points: Point[][], closed = false) =>
    points.map((each) => outline(view, each, closed)).join('');
  const add = (d: string, stroke: string, wide: number, dashes?: string) =>
    g.append(make('path', { d, stroke, 'stroke-width': wide, 'stroke-dasharray': dashes, class: 'dobby-map-line' }));

  // Where the record ends, the map says so: an empty land would look like one without streets.
  const [[left, top], [right, bottom]] = [view.to([-ground.half, ground.half]), view.to([ground.half, -ground.half])];
  g.append(
    make('rect', { width: '100%', height: '100%', fill: 'var(--tint)' }),
    make('rect', { x: left, y: top, width: right - left, height: bottom - top, fill: 'var(--land)' }),
  );
  for (const [kind, colour] of AREAS) {
    const areas = ground[kind];
    if (areas?.length) g.append(make('path', { d: lines(areas, true), fill: `var(${colour})` }));
  }
  if (ground.path?.length) add(lines(ground.path), 'var(--path)', Math.max(0.8, 1.6 * view.size), '3 2');
  // All edges first, so that no edge crosses a street where two of them meet.
  for (const edge of [1.6, 0]) {
    for (const { kind, wide, colour } of WAYS) {
      const ways = ground[kind];
      if (!ways?.length) continue;
      const width = Math.max(2, wide * view.size * 0.9) + edge;
      add(lines(ways), edge ? 'var(--street-edge)' : `var(${colour})`, width);
    }
  }
}

/** The names of streets, along them, where nothing else stands. */
export function nameStreets(g: SVGElement, ground: Streets, view: View, room: Room): void {
  for (const [name, from, to] of ground.names ?? []) {
    const [[x, y], [u, v]] = [view.to(from), view.to(to)];
    const [middleX, middleY] = [(x + u) / 2, (y + v) / 2];
    const long = wideOf(name, 13);
    if (long > (Math.hypot(u - x, v - y) / (ground.whole ? 1 : 0.3)) * 0.95) continue;
    let turn = (Math.atan2(v - y, u - x) * 180) / Math.PI;
    if (Math.abs(turn) > 90) turn += 180;
    const radians = (turn * Math.PI) / 180;
    const wide = Math.max(9, (Math.abs(Math.cos(radians)) * long) / 2);
    const tall = Math.max(8, (Math.abs(Math.sin(radians)) * long) / 2);
    if (!room.take([middleX - wide, middleY - tall, middleX + wide, middleY + tall])) continue;
    g.append(make('text', {
      x: middleX, y: middleY + 4, transform: `rotate(${turn} ${middleX} ${middleY})`,
      'text-anchor': 'middle', class: 'dobby-map-name',
    }, name));
  }
}

export function drawScale(g: SVGElement, view: View, room: Room, width: number, height: number): void {
  const metres = [50, 100, 200, 500, 1000, 2000, 5000].find((each) => each * view.size > 60) ?? 10_000;
  const start = width - 14 - metres * view.size;
  room.block(width - 60, height - 20, 60);
  g.append(
    make('path', { d: `M${start} ${height - 18}v6h${metres * view.size}v-6`, class: 'dobby-lead' }),
    make('text', { x: width - 16, y: height - 21, 'text-anchor': 'end', class: 'dobby-halo', style: 'font-size:13px' }, `${metres} m`),
  );
}
