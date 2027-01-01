import { listed, parts, textsIn } from './words.ts';

const LEAST = 11; // pixels, for a word on a phone

/** Words that nobody can read on a phone, however they came to be so small. */
export function smallWords(): string[] {
  const small: [size: number, words: string][] = [];
  for (const part of parts()) {
    // A sheet that keeps its layout can be made larger: what counts is how large it gets.
    const larger = part.matches('.dobby-kept') ? 1 / Number(getComputedStyle(part).zoom) : 1;
    for (const [element, text] of textsIn(part)) {
      const size = parseFloat(getComputedStyle(element).fontSize) * scaleOf(element) * larger;
      if (size < LEAST - 0.05) small.push([size, text.data]);
    }
  }
  if (!small.length) return [];
  small.sort(([a], [b]) => a - b);
  return [`phone: words under ${LEAST} px, the smallest ${small[0]?.[0].toFixed(1)}: ` +
    `${listed(small.map(([, words]) => words))}. Write larger, or draw about 360 wide and let it be tall`];
}

/** How much larger or smaller an element is drawn than its styles say. */
function scaleOf(element: Element): number {
  if (element instanceof SVGGraphicsElement) {
    const { a, b, c, d } = element.getScreenCTM() ?? new DOMMatrix();
    return Math.sqrt(Math.abs(a * d - b * c));
  }
  let block = element as HTMLElement;
  while (getComputedStyle(block).display === 'inline' && block.parentElement) block = block.parentElement;
  const { width, height } = block.getBoundingClientRect();
  const own = block.offsetWidth * block.offsetHeight;
  const scale = own ? Math.sqrt((width * height) / own) : 1;
  return Math.abs(scale - 1) < 0.05 ? 1 : scale; // the own width and height are rounded
}
