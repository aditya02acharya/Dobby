import { html, make } from '../dom.ts';
import { type Drawing, drawing } from '../drawing.ts';
import { phrase } from '../phrases.ts';
import { Room, wideOf } from '../room.ts';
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
  const says = html('p', { class: 'dobby-small dobby-map-says' });
  const button = html('button', {
    class: 'dobby-box dobby-noprint dobby-near',
    onclick: () => {
      closer = !closer;
      button.textContent = phrase(closer ? 'All of it' : 'Closer');
      drawn.again();
    },
  }, phrase('Closer'));
  box.append(button); // before the drawing, which looks at how large it is
  const drawn = drawing(box, options.height ?? tall, (svg, width, height) => {
    const [g, room, now] = [clipped(svg, width, height), new Room(width, height), places()];
    const look = now.find(({ on, at }) => on && at) ?? now.find(({ at }) => at);
    const view = streetsView(
      ground.half, corners(now), width, height, (closer && look?.at) || undefined);
    svg.toggleAttribute('data-closer', closer);
    const at = now.flatMap((place) => place.at ? [{ place, spot: view.to(place.at) }] : []);
    const marks = at.filter(({ place }) => !place.small || place.on);
    placeButton(button, marks.map(({ spot }) => spot), room, width);
    room.take([4, height - 24, 12 + wideOf(ground.credit, 13), height - 3]);
    const cutOff = at.filter(({ spot: [x, y] }) => x < 0 || y < 0 || x > width || y > height);
    says.replaceChildren(...sayWays(now), ...sayCutOff(cutOff.map(({ place }) => place)));
    drawStreets(g, ground, view);
    drawScale(g, view, room, width, height);
    drawPlaces(g, now, view, room, pick);
    g.append(make('text', { x: 8, y: height - 8, class: 'dobby-halo', style: 'font-size:12px' }, ground.credit));
    nameStreets(g, ground, view, room);
  }, options.label);
  drawn.svg.after(says);
  walkWithKeys(drawn.svg, () => places().filter(({ number }) => number).map(({ id }) => id), pick);
  return drawn;
}

const CORNER = 10; // pixels from the button to the edges, as in styles/places.css
const MARK = 16; // the radius of a mark

/** The button stands on no goal: in the one corner, in the other, or below the map. */
function placeButton(
  button: HTMLElement, spots: readonly [number, number][], room: Room, width: number,
): void {
  const [wide, tall] = [button.offsetWidth, button.offsetHeight];
  const hides = (left: number) => spots.some(([x, y]) =>
    x > left - MARK && x < left + wide + MARK && y > CORNER - MARK && y < CORNER + tall + MARK);
  const [right, left] = [width - CORNER - wide, CORNER];
  const free = [right, left].find((each) => !hides(each));
  button.classList.toggle('dobby-other', free === left);
  button.classList.toggle('dobby-below', free === undefined);
  if (free !== undefined) room.take([free, CORNER, free + wide, CORNER + tall]);
}

/** Only one way is drawn, and nobody may think that there are no others. */
function sayWays(places: Place[]): Node[] {
  const chosen = places.find(({ on, walk, about }) => on && walk && !about);
  if (!chosen || places.filter(({ walk }) => walk).length < 2) return [];
  return [
    html('span', {}, `${phrase('Only the way to # is drawn.', chosen.number ?? chosen.name)} `),
    html('span', { class: 'dobby-noprint' }, `${phrase('Press another place to see its way.')} `),
  ];
}

/** What lies outside of the map: by its number, and those without one by how many they are. */
function sayCutOff(places: Place[]): Node[] {
  if (!places.length) return [];
  const named = places.filter(({ small, on }) => !small || on).map(({ number, name }) => String(number ?? name));
  const more = places.length - named.length;
  const list = [...named, ...(more ? [`+${more}`] : [])].join(', ');
  return [html('span', {}, phrase('Not in this view: #', list))];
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
