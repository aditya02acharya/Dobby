import { all } from '../dom.ts';

const SLACK = 4; // pixels of a mark that may be cut

/** Places that a map has to show and that lie beyond its edge, or are cut off by the page. A map
 *  that somebody looks at from near says itself what is not in sight. */
export function goalsOutside(): string[] {
  return all<SVGSVGElement>('main svg:not([data-closer])').flatMap((svg) => {
    const marks = all<SVGGElement>(':is(.dobby-map-mark, .dobby-map-start)', svg);
    if (!marks.length || !svg.checkVisibility()) return [];
    const frame = seenOf(svg);
    const outside = marks.filter((mark) => {
      const at = (mark.querySelector('circle:not(.dobby-map-finger)') ?? mark).getBoundingClientRect();
      return at.left < frame.left - SLACK || at.right > frame.right + SLACK ||
        at.top < frame.top - SLACK || at.bottom > frame.bottom + SLACK;
    }).map((mark) => mark.textContent || 'the start');
    if (!outside.length) return [];
    return [`map: ${outside.join(', ')} ${outside.length > 1 ? 'lie' : 'lies'} outside of its frame. ` +
      'Give the map more room, or take the place out of the list'];
  });
}

/** The part of a drawing that nothing around it cuts off. */
function seenOf(svg: SVGSVGElement) {
  let { left, right, top, bottom } = svg.getBoundingClientRect();
  for (let around = svg.parentElement; around; around = around.parentElement) {
    if (!/hidden|clip/.test(getComputedStyle(around).overflow)) continue;
    const edge = around.getBoundingClientRect();
    [left, right] = [Math.max(left, edge.left), Math.min(right, edge.right)];
    [top, bottom] = [Math.max(top, edge.top), Math.min(bottom, edge.bottom)];
  }
  return { left, right, top, bottom };
}
