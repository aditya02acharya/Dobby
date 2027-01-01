import { make } from '../dom.ts';
import { phrase } from '../phrases.ts';
import { type Room, written } from '../room.ts';
import { apart, outline, type View } from './geometry.ts';
import type { PlaceOnRecord } from './streets.ts';

export interface Place extends PlaceOnRecord {
  id: string;
  name: string;
  /** Its number in the list. The place that one starts from has none. */
  number?: number;
  /** Chosen: its way is drawn. */
  on?: boolean;
  /** Something speaks against it, in a few words. */
  note?: string;
  /** One of many: a small dot without a number, until it is chosen. */
  small?: boolean;
}

interface Mark {
  place: Place;
  at: [number, number];
  radius: number;
}

export function drawPlaces(
  g: SVGElement, places: Place[], view: View, room: Room, pick: (id: string) => void,
): void {
  const known = places.filter((each) => each.at);
  const press = (id: string) => ({ onclick: () => pick(id) });
  for (const { id, name, at, small, on } of known) {
    if (!small || on || !at) continue;
    const [cx, cy] = view.to(at);
    g.append(make('circle', { cx, cy, r: 3.5, ...press(id), class: 'dobby-map-dot' }, make('title', {}, name)));
  }
  const main = known.filter(({ small, on }) => !small || on);
  const marks = (which: Place[]): Mark[] => which.map((place) => ({
    place, at: view.to(place.at ?? [0, 0]), radius: place.number ? 15 : 8,
  }));
  const sure = marks(main.filter(({ about }) => !about));
  const unsure = marks(main.filter(({ about }) => about));
  apart(sure);
  for (const { at, radius } of sure) room.block(...at, radius);

  const way = sure.find(({ place }) => place.on)?.place.walk;
  if (way) {
    keepClear(way.map(view.to), room);
    const d = outline(view, way);
    g.append(make('path', { d, class: 'dobby-map-walk-under' }), make('path', { d, class: 'dobby-map-walk' }));
  }
  for (const { place, at: [cx, cy] } of unsure) {
    const r = Math.max(24, (place.about ?? 0) * view.size);
    g.append(make('circle', { cx, cy, r, ...press(place.id), class: `dobby-map-area${place.on ? ' dobby-on' : ''}` }));
  }
  const words = make('g'); // below the marks, or a name or its line hides the number of another place
  g.append(words);
  const chosenLast = [...sure].sort((a, b) => Number(a.place.on ?? 0) - Number(b.place.on ?? 0));
  for (const mark of chosenLast) g.append(numbered(mark, press));

  const chosenFirst = [...unsure, ...chosenLast.reverse()]
    .sort((a, b) => Number(b.place.on ?? 0) - Number(a.place.on ?? 0));
  for (const { place, at, radius } of chosenFirst) {
    const { name, number, on, note, about } = place;
    if (about) {
      const lines = [
        { text: `${number}  ${name}`, weight: 700 },
        { text: phrase('somewhere in here'), size: 14, italic: true },
      ];
      words.append(...written(room.on(...at, lines, true), at));
      continue;
    }
    const lines = [{ text: name, weight: on || !number ? 700 : 500 }];
    const more = note ? [{ text: note, size: 14, italic: true }] : [];
    const placed = room.beside(...at, radius, [...lines, ...more], Boolean(on) || !number);
    words.append(...written(placed, at));
  }
}

/** No words on the way itself. */
function keepClear(way: [number, number][], room: Room): void {
  way.slice(1).forEach(([x, y], index) => {
    const [fromX, fromY] = way[index] ?? [x, y];
    const steps = Math.ceil(Math.hypot(x - fromX, y - fromY) / 14);
    for (let step = 1; step < steps; step += 1) {
      const far = step / steps;
      room.block(fromX + (x - fromX) * far, fromY + (y - fromY) * far, 5);
    }
  });
}

function numbered(
  { place: { id, number, on, note }, at: [cx, cy], radius }: Mark,
  press: (id: string) => { onclick: () => void },
): SVGElement {
  const state = `${on ? ' dobby-on' : ''}${note ? ' dobby-doubtful' : ''}`;
  if (!number) return make('g', { class: 'dobby-map-start' }, make('circle', { cx, cy, r: 7 }));
  return make('g', { ...press(id), class: `dobby-map-mark${state}` },
    make('circle', { cx, cy, r: radius + 7, class: 'dobby-map-finger' }),
    make('circle', { cx, cy, r: 14 }),
    make('text', { x: cx, y: cy + 5, 'text-anchor': 'middle' }, String(number)));
}
