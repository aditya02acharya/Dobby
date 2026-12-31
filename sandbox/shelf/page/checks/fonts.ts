// Drawings whose words look different on another machine.
import { all } from '../dom.ts';
import { listed, textsIn } from './words.ts';

/** Drawings whose words look different, or do not fit, where the reader has other fonts. */
export function foreignFonts(): string[] {
  const own = new Set([...document.fonts].map(({ family }) => plainName(family)));
  const foreign = new Set<string>();
  for (const svg of all<SVGSVGElement>('main svg')) {
    if (svg.parentElement?.closest('svg')) continue;
    for (const [element] of textsIn(svg)) {
      const first = plainName(getComputedStyle(element).fontFamily.split(',')[0] ?? '');
      if (!own.has(first)) foreign.add(first);
    }
  }
  const found = foreign.size
    ? [`drawing: its words are set in ${listed(foreign)}, a font of the reader's machine. ` +
      'Leave the font out and it gets the one of the page, or draw the letters as shapes']
    : [];
  const alone = all<HTMLImageElement>('main img[src^="data:image/svg+xml"]')
    .some(({ src }) => needsFonts(new DOMParser().parseFromString(sourceOf(src), 'image/svg+xml')));
  return alone ? [...found, NO_FONTS] : found;
}

const plainName = (family: string): string => family.trim().replace(/^["']|["']$/g, '').toLowerCase();

/** What is wrong with a drawing that needs fonts and stands by itself. */
export const NO_FONTS = 'drawing: a picture has words in a font of the reader\'s machine, because the fonts of the ' +
  'page do not reach into it. Draw the letters as shapes, or put the svg itself into the page';

/** Whether a drawing that stands by itself has words, and no font for them. */
export const needsFonts = (drawing: ParentNode): boolean =>
  all<Element>('text', drawing).some((text) => text.textContent?.trim()) &&
  !all<Element>('style', drawing).some((style) => style.textContent?.includes('@font-face'));

function sourceOf(address: string): string {
  const comma = address.indexOf(',');
  const [head, body] = [address.slice(0, comma), address.slice(comma + 1)];
  if (!/;base64$/i.test(head)) return unescaped(body);
  return new TextDecoder().decode(Uint8Array.from(atob(unescaped(body)), (sign) => sign.charCodeAt(0)));
}

/** A browser also takes an address with a bare `%` in it, such as `width="100%"`. */
const unescaped = (text: string): string =>
  text.replace(/(%[\da-f]{2})+/gi, (signs) => {
    try {
      return decodeURIComponent(signs);
    } catch {
      return signs;
    }
  });
