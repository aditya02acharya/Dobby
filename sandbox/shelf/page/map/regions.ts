import { make } from '../dom.ts';
import { type Line, type Room, written } from '../room.ts';
import { middleOf, outline, type Region, type View } from './geometry.ts';

export interface RegionLook {
  /** Which are drawn with a strong edge. */
  outline: (id: string) => boolean;
  colour: (id: string) => string;
  /** What stands on a region, for a map of this width. Where there is no room, the last line. */
  words?: (region: Region, width: number) => Line[];
  pick: (id: string) => void;
}

export function drawRegions(
  g: SVGElement, regions: readonly Region[], look: RegionLook, view: View, room: Room, width: number,
): void {
  // Those with an edge come last, so that no neighbour covers it, and find room first.
  const edged = regions.filter(({ id }) => look.outline(id));
  const plain = regions.filter(({ id }) => !look.outline(id));
  for (const region of [...plain, ...edged]) {
    g.append(make('path', {
      d: region.shape.map((ring) => outline(view, ring, true)).join(''),
      fill: look.colour(region.id),
      class: `dobby-map-region${edged.includes(region) ? ' dobby-on' : ''}`,
      onclick: () => look.pick(region.id),
    }, make('title', {}, region.name)));
  }
  for (const region of look.words ? [...edged, ...plain] : []) {
    const at = view.to(middleOf(region));
    g.append(...written(room.on(...at, look.words?.(region, width) ?? [], false), at));
  }
}
