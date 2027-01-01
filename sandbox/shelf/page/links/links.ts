// <figure data-links="#list">: how things hang together, drawn in rows from the items of a list,
// <li data-link="a+b c" data-as="over" data-word="father?">. One with a doubt in it is dashed.
import { all, make, wanted } from '../dom.ts';
import { type Drawing, drawing } from '../drawing.ts';
import { numberItem, pickOf, pressToChoose, showChosen } from '../listing.ts';
import { phrase } from '../phrases.ts';
import type { Page } from '../page.ts';
import { type Link, rowsOf, type Spot } from './rows.ts';

type Things = Record<string, string | [name: string, more?: string]>;

interface Item extends Link {
  id: string;
  item: HTMLElement;
  word: string;
  unsure: boolean;
}

const ROW = 124; // between two rows, and between two things in a row where the drawing is turned
const TURNED_ROW = 62;
const MOST = 25; // things in one drawing

export function drawLinks(box: HTMLElement, page: Page): void {
  const list = wanted(box.dataset.links, 'data-links');
  const items = all('[data-link]', list).map(itemOf);
  if (!items.length) {
    box.remove(); // as with a map: the words say that nothing was found
    return;
  }
  const pick = pickOf(list);
  const things = thingsFor(items, page);
  const many = Object.keys(things).length;
  if (many > MOST) {
    throw new Error(`${many} things are too many for one drawing, because their lines cross. Make a ` +
      `figure and a list for each group of up to ${MOST}, or leave the figure out: the list says it in words`);
  }
  page.state.picks.add(pick);
  const spots = rowsOf(Object.keys(things), items);
  for (const { item, id } of items) {
    numberItem(item, id);
    pressToChoose(item, () => page.set({ [pick]: id }));
  }
  const chosen = () => String(page.state.values()[pick]);
  const label = phrase(
    'How # things hang together. The list says the same in words.', many);
  const rows = Math.max(...[...spots.values()].map(({ row }) => row)) + 1;
  const wide = Math.max(...[...spots.values()].map(({ across }) => across)) + 1;
  const drawn: Drawing = drawing(
    box,
    (width) => (isTurned(width) ? wide * TURNED_ROW + 20 : rows * ROW - 20),
    (svg, width) => {
      const layout = { spots, rows, wide, width, turned: isTurned(width) };
      paint(svg, things, items, layout, chosen(), (id) => page.set({ [pick]: id }));
    },
    label,
  );
  document.fonts.ready.then(drawn.again); // the words are measured, and were in another typeface
  page.on(() => {
    for (const { item, id } of items) showChosen(item, id === chosen());
    drawn.again();
  });
}

/** The things of one drawing: those that its list links, and those that no list on the page does. */
function thingsFor(items: Item[], page: Page): Things {
  const things = (page.data as { things?: Things } | null)?.things;
  if (!things) throw new Error('data has no `things`');
  const namedIn = (links: Link[]) =>
    new Set(links.flatMap(({ from, with: second, to }) => [from, second, to]));
  const [own, linked] = [namedIn(items), namedIn(all('[data-link]').map(itemOf))];
  return Object.fromEntries(Object.entries(things).filter(([id]) => own.has(id) || !linked.has(id)));
}

function itemOf(item: HTMLElement, index: number): Item {
  const [above = '', to = ''] = (item.dataset.link ?? '').trim().split(/\s+/);
  const [from = '', second] = above.split('+');
  return {
    from, with: second, to, item,
    id: String(index + 1),
    beside: item.dataset.as === 'beside',
    word: item.dataset.word ?? '',
    unsure: item.querySelector('.dobby-unsure') !== null,
  };
}

/** On a phone the rows become columns, because names need more room than the lines between them. */
const isTurned = (width: number): boolean => width < 640;

interface Layout {
  spots: Map<string, Spot>;
  rows: number;
  wide: number;
  width: number;
  turned: boolean;
}

function paint(
  svg: SVGSVGElement, things: Things, items: Item[], layout: Layout, chosen: string,
  choose: (id: string) => void,
): void {
  const { spots, rows, wide, width, turned } = layout;
  const place = (id: string): [number, number] => {
    const { row, across } = spots.get(id) as Spot;
    return turned
      ? [(width * (row + 0.5)) / rows, 40 + across * TURNED_ROW]
      : [(width * (across + 0.5)) / wide, 34 + row * ROW];
  };
  const words: SVGElement[] = [];
  const chosenLast = [...items].sort((a, b) => Number(a.id === chosen) - Number(b.id === chosen));
  for (const each of chosenLast) {
    const { d, at, anchor } = way(each, items, layout, place);
    const press = { d, onclick: () => choose(each.id) };
    const state = `${each.id === chosen ? ' dobby-on' : ''}${each.unsure ? ' dobby-doubtful' : ''}`;
    svg.append(
      make('path', { ...press, class: 'dobby-links-finger' }),
      make('path', { ...press, class: `dobby-links-line${state}` }),
    );
    if (each.word) {
      words.push(make('text', { x: at[0], y: at[1], 'text-anchor': anchor, class: 'dobby-halo dobby-links-word' }, each.word));
    }
  }
  const room = Math.min(150, width / (turned ? rows : wide) - 14);
  const lit = items.find(({ id }) => id === chosen);
  for (const [id, thing] of Object.entries(things)) {
    const [name, more = ''] = typeof thing === 'string' ? [thing] : thing;
    const [x, y] = place(id);
    const on = lit && [lit.from, lit.with, lit.to].includes(id);
    const said = [
      make('text', { x, y: y - 3, 'text-anchor': 'middle', class: 'dobby-links-name' }, name),
      make('text', { x, y: y + 14, 'text-anchor': 'middle', class: 'dobby-links-more' }, more),
    ];
    svg.append(
      make('rect', { x: x - room / 2, y: y - 22, width: room, height: 44, class: `dobby-links-thing${on ? ' dobby-on' : ''}` }),
      ...said,
    );
    for (const text of said) shorten(text, room - 6);
  }
  svg.append(...words);
}

/** Cuts words that are wider than their room, and keeps all of them for whoever points at them. */
function shorten(text: SVGTextElement, room: number): void {
  const whole = text.textContent ?? '';
  const signs = [...whole];
  while (signs.length > 1 && text.getComputedTextLength() > room) {
    signs.pop();
    text.textContent = `${signs.join('').trimEnd()}…`;
  }
  if (signs.length < [...whole].length) text.append(make('title', {}, whole));
}

/** The line of one link, with corners, and where its word stands. */
function way(
  { from, with: second = from, to, beside, unsure }: Item, items: Item[],
  { spots, rows, width, turned }: Layout, place: (id: string) => [number, number],
): { d: string; at: [number, number]; anchor: string } {
  const [[x, y], [u, v]] = [place(from), place(to)];
  if (beside) {
    return turned
      ? { d: `M${x} ${y}V${v}`, at: [(x + u) / 2 + 8, (y + v) / 2 + 5], anchor: 'start' }
      : { d: `M${x} ${y}H${u}`, at: [(x + u) / 2, (y + v) / 2 - 8], anchor: 'middle' };
  }
  const [otherX, otherY] = place(second);
  const [startX, startY] = [(x + otherX) / 2, (y + otherY) / 2];
  // Lines from different parents turn at different heights, so that they do not run into one.
  const row = spots.get(from)?.row;
  const key = (link: Link, doubt: boolean) => `${link.from} ${link.with ?? link.from} ${doubt}`;
  const families = [...new Set(items
    .filter((each) => !each.beside && spots.get(each.from)?.row === row)
    .map((each) => key(each, each.unsure)))];
  const own = families.indexOf(key({ from, with: second, to, beside }, unsure));
  const step = (own - (families.length - 1) / 2) * 9;
  if (turned) {
    const half = x + width / rows / 2 + step * 0.6;
    return { d: `M${startX} ${startY}H${half}V${v}H${u}`, at: [u, v - 26], anchor: 'middle' };
  }
  const half = y + 60 + step;
  return { d: `M${startX} ${startY}V${half}H${u}V${v}`, at: [u + 8, (half + v - 22) / 2 + 6], anchor: 'start' };
}
