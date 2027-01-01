// How a sheet comes out of the printer, found out without one: the page is given its styles for
// print, and the sheet is broken into columns of the size of a page. The browser breaks columns by
// the same rules as pages.
import { all } from '../dom.ts';
import { listed, textsIn } from './words.ts';

/** The names that `size` may have, and the short and the long side in millimetres. */
const SHEETS: Record<string, readonly [short: number, long: number]> = {
  a3: [297, 420], a4: [210, 297], a5: [148, 210], b4: [250, 353], b5: [176, 250], 'jis-b4': [257, 364],
  'jis-b5': [182, 257], letter: [215.9, 279.4], legal: [215.9, 355.6], ledger: [279.4, 431.8],
};
const LITTLE = 0.25; // of a page: less than this at the end of a text stands alone

/** The room inside the margins, and how wide the whole sheet is. */
interface Paper {
  width: number;
  height: number;
  across: number;
}

/** Parts of a sheet that land alone on another printed page. */
export function leftAlone(): string[] {
  const sheets = all('main.dobby-paper');
  if (!sheets.length) return [];
  const [across, down] = [scrollX, scrollY];
  dispatchEvent(new Event('beforeprint'));
  let back = () => {};
  try {
    const paper = paperOf();
    back = asInPrint(paper.across);
    return sheets.flatMap((sheet, index) => faultOf(sheet, index + 1, paper));
  } finally {
    back();
    dispatchEvent(new Event('afterprint'));
    scrollTo(across, down);
  }
}

function faultOf(sheet: HTMLElement, number: number, { width, height }: Paper): string[] {
  const backs = [restyle(sheet, `width:${width}px!important;height:${height}px!important;` +
    `columns:${width}px auto!important;column-gap:0!important;column-fill:auto!important`)];
  try {
    const begins = beginPages(sheet, backs);
    const { left, right, top } = sheet.getBoundingClientRect();
    const fromRight = getComputedStyle(sheet).direction === 'rtl';
    const pageOf = (rect: DOMRect) =>
      Math.floor(((fromRight ? right - rect.right : rect.left - left) + 1) / width);
    const rects = all('*', sheet).flatMap((each) => [...each.getClientRects()]).filter((rect) => rect.height);
    const last = rects.reduce((most, rect) => Math.max(most, pageOf(rect)), 0);
    if (!last) return [];
    const isWhole = sheet.matches('.dobby-whole');
    if (!isWhole && begins.some((part) => pageOf(part.getBoundingClientRect()) === last)) return [];
    const filled = rects.reduce((most, rect) => pageOf(rect) === last ? Math.max(most, rect.bottom - top) : most, 0);
    if (!isWhole && filled > height * LITTLE) return [];
    const alone = [...textsIn(sheet)].filter(([, text]) => pageOf(placeOf(text)) >= (isWhole ? 1 : last));
    const what = listed(alone.map(([, text]) => text.data)) || 'a part of it';
    return [`print: sheet ${number} needs ${last + 1} pages, and ${what} would stand alone on ` +
      `${isWhole && last > 1 ? 'the others' : 'the last'}. Shorten it or make it smaller` +
      (isWhole ? ', or make it two sheets' : '')];
  } finally {
    for (const back of backs) back();
  }
}

/** Adds to the style of an element, until what it gives is called. */
function restyle(element: HTMLElement, more: string): () => void {
  const written = element.getAttribute('style');
  element.setAttribute('style', `${written ?? ''};${more}`);
  return () => {
    if (written === null) element.removeAttribute('style');
    else element.setAttribute('style', written);
  };
}

/** The parts that are written to begin a page. Here they begin a column, which is another word. */
function beginPages(sheet: HTMLElement, backs: (() => void)[]): Element[] {
  const isPage = (value: string) => /^(page|left|right|recto|verso)$/.test(value);
  return all('*', sheet).flatMap((part) => {
    const { breakBefore, breakAfter, breakInside } = getComputedStyle(part);
    const [before, after] = [isPage(breakBefore), isPage(breakAfter)];
    const more = (before ? 'break-before:column!important;' : '') + (after ? 'break-after:column!important;' : '') +
      (breakInside === 'avoid-page' ? 'break-inside:avoid!important' : '');
    if (more) backs.push(restyle(part, more));
    return [before && part, after && part.nextElementSibling].filter((each) => each instanceof Element);
  });
}

function placeOf(text: Text): DOMRect {
  const range = document.createRange();
  range.selectNodeContents(text);
  return range.getClientRects()[0] ?? new DOMRect();
}

/** Every rule on the page, also those within others. */
function* rulesOf(rules: CSSRuleList): Generator<CSSRule> {
  for (const rule of rules) {
    yield rule;
    if (rule instanceof CSSGroupingRule || rule instanceof CSSStyleRule) yield* rulesOf(rule.cssRules);
  }
}
const allRules = (): CSSRule[] => [...document.styleSheets].flatMap((sheet) => [...rulesOf(sheet.cssRules)]);

/** Turns the styles on that hold in print on paper this wide, until what it gives is called. */
function asInPrint(across: number): () => void {
  const lists = [
    ...[...document.styleSheets].map(({ media }) => media),
    ...allRules().flatMap((rule) => rule instanceof CSSMediaRule ? [rule.media] : []),
  ];
  const changed = lists.map((media): [MediaList, string] => [media, media.mediaText]);
  for (const [media, words] of changed) media.mediaText = inPrint(words, across);
  return () => {
    for (const [media, words] of changed) media.mediaText = words;
  };
}

/** A condition as it holds in print. No reader of a page has a `tty`. */
function inPrint(words: string, across: number): string {
  const answer = (holds: boolean) => (holds ? '(min-width: 0px)' : '(max-width: 0px)');
  return words.replace(/\bprint\b/g, 'all').replace(/\bscreen\b/g, 'tty')
    .replace(/\((min|max)-width: ([\d.]+[a-z]+)\)/g, (_, side, length) =>
      answer(side === 'min' ? across >= pixels(length) : across <= pixels(length)))
    .replace(/\(width ([<>])(=?) ([\d.]+[a-z]+)\)/g, (_, sign, equal, length) => {
      const more = across - pixels(length);
      return answer((equal && !more) || (sign === '<' ? more < 0 : more > 0));
    });
}

/** The paper that the page asks for. */
function paperOf(): Paper {
  let [size, margins] = ['', [0, 0, 0, 0]];
  for (const rule of allRules()) {
    if (!(rule instanceof CSSPageRule) || rule.selectorText) continue;
    size = rule.style.getPropertyValue('size') || size;
    const own = ['top', 'right', 'bottom', 'left'].map((side) => rule.style.getPropertyValue(`margin-${side}`));
    margins = margins.map((margin, side) => (own[side] ? pixels(own[side]) : margin));
  }
  const [first, second = first] = (size.match(/[\d.]+(mm|cm|in|pt|px)/g) ?? []).map(pixels);
  const name = size.toLowerCase().split(' ').find((word) => word in SHEETS) ?? 'a4';
  const [short, long] = (SHEETS[name] ?? []).map((side) => pixels(`${side}mm`)) as [number, number];
  const [across, tall] = first && second
    ? [first, second] : /landscape/i.test(size) ? [long, short] : [short, long];
  const [top = 0, right = 0, bottom = 0, left = 0] = margins;
  return { width: across - left - right, height: tall - top - bottom, across };
}

const UNITS: Record<string, number> = { mm: 96 / 25.4, cm: 96 / 2.54, in: 96, pt: 96 / 72, px: 1, em: 16, rem: 16 };
const pixels = (length: string): number => parseFloat(length) * (UNITS[length.replace(/^[\d.]+/, '')] ?? 0);
