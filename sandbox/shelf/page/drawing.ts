import { make } from './dom.ts';
import { part } from './faults.ts';

export interface Drawing {
  svg: SVGSVGElement;
  again: () => void;
}

/** Draws into a new `svg` at the top of `box`, and again whenever the box gets another width. What
 *  cannot be drawn is named and left out, because an old or half a drawing says something wrong. */
export function drawing(
  box: HTMLElement,
  height: number | ((width: number) => number),
  paint: (svg: SVGSVGElement, width: number, height: number) => void,
  label: string,
): Drawing {
  const svg = make('svg', { role: 'img', 'aria-label': label });
  box.prepend(svg);
  let drawnAt = 0;
  const again = () => {
    const width = box.clientWidth;
    if (!width) return;
    drawnAt = width;
    svg.replaceChildren();
    const drawn = part(`drawing “${label}”`, () => {
      const tall = typeof height === 'function' ? height(width) : height;
      svg.setAttribute('viewBox', `0 0 ${width} ${tall}`);
      svg.setAttribute('height', String(tall));
      paint(svg, width, tall);
      return true;
    });
    svg.toggleAttribute('hidden', !drawn);
  };
  again();
  new ResizeObserver(() => {
    if (box.clientWidth !== drawnAt) again();
  }).observe(box);
  return { svg, again };
}
