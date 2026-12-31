import { html, make } from '../dom.ts';
import { type Drawing, drawing } from '../drawing.ts';
import { phrase } from '../phrases.ts';
import { Room } from '../room.ts';
import { type Point, type Region, regionsView, streetsView } from './geometry.ts';
import { drawPlaces, type Place } from './places.ts';
import { drawRegions, type RegionLook } from './regions.ts';
import { drawScale, drawStreets, nameStreets, type Streets } from './streets.ts';

interface Common {
  /** Says in words what the map shows. */
  label: string;
  height?: (width: number) => number;
  /** A person pressed a place or a region, or came to it with the arrow keys. */
  pick: (id: string) => void;
}
export type MapOptions = Common &
  (({ ground: { regions: Region[] } } & RegionLook) | { ground: Streets; places: () => Place[] });

const tall = (width: number): number => Math.min(width * 1.05, 560);

/** A map of streets with places on it, or of regions with a colour each. */
export function map(box: HTMLElement, options: MapOptions): Drawing {
  if (!('places' in options)) {
    const { regions } = options.ground;
    const drawn = drawing(box, options.height ?? tall, (svg, width, height) => {
      const [g, room] = [clipped(svg, width, height), new Room(width, height)];
      drawRegions(g, regions, options, regionsView(regions, width, height), room, width);
    }, options.label);
    walkWithKeys(drawn.svg, () => regions.map(({ id }) => id), options.pick);
    return drawn;
  }

  const { ground, places, pick } = options;
  if (!ground.credit) throw new Error('the record does not say whose streets these are');
  let closer = false;
  const drawn = drawing(box, options.height ?? tall, (svg, width, height) => {
    const [g, room, now] = [clipped(svg, width, height), new Room(width, height), places()];
    const look = now.find(({ on, at }) => on && at) ?? now.find(({ at }) => at);
    const view = streetsView(
      ground.half, corners(now), width, height, (closer && look?.at) || undefined);
    drawStreets(g, ground, view);
    drawScale(g, view, room, width, height);
    drawPlaces(g, now, view, room, pick);
    g.append(make('text', { x: 8, y: height - 8, class: 'halo', style: 'font-size:12px' }, ground.credit));
    nameStreets(g, ground, view, room);
  }, options.label);
  const button = html('button', {
    class: 'box noprint near',
    onclick: () => {
      closer = !closer;
      button.textContent = phrase(closer ? 'All of it' : 'Closer');
      drawn.again();
    },
  }, phrase('Closer'));
  box.append(button);
  walkWithKeys(drawn.svg, () => places().filter(({ number }) => number).map(({ id }) => id), pick);
  return drawn;
}

/** Everything that has to be in sight. An area counts with its whole edge. */
const corners = (places: Place[]): Point[] =>
  places.flatMap(({ at, about = 0, small, on }): Point[] =>
    !at || (small && !on) ? [] : [[at[0] - about, at[1] - about], [at[0] + about, at[1] + about]]);

function clipped(svg: SVGSVGElement, width: number, height: number): SVGGElement {
  const id = `clip-${Math.random().toString(36).slice(2)}`;
  const g = make('g', { 'clip-path': `url(#${id})` });
  const edge = make('clipPath', { id }, make('rect', { width, height }));
  svg.append(make('defs', {}, edge), g);
  return g;
}

function walkWithKeys(svg: SVGSVGElement, ids: () => string[], pick: (id: string) => void): void {
  let at = -1;
  svg.tabIndex = 0;
  svg.addEventListener('keydown', (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    const all = ids();
    if (!step || !all.length) return;
    event.preventDefault();
    at = at < 0 && step < 0 ? all.length - 1 : (at + step + all.length) % all.length;
    pick(all[at] ?? '');
  });
}
