// <figure data-map="#list" data-ground="streets">: the items of a list, <li data-place="id">, on
// the streets of a record. Places come from the record only.
import { all, html, read, wanted } from '../dom.ts';
import { fault } from '../faults.ts';
import { numberItem, pickOf, pressToChoose, showChosen } from '../listing.ts';
import { phrase } from '../phrases.ts';
import type { Page } from '../page.ts';
import { map } from './map.ts';
import type { Place } from './places.ts';
import type { Streets } from './streets.ts';

const FEW = 9; // with numbers. More of them cover the streets and each other
const REST = 3; // that few more are not worth a list of their own

export function drawMap(box: HTMLElement, page: Page): void {
  const list = wanted(box.dataset.map, 'data-map');
  const items = all('[data-place]', list);
  if (!items.length) {
    box.remove(); // a map of nothing says less than the words that nothing was found
    return;
  }
  const pick = pickOf(list);
  page.state.picks.add(pick);
  const ground = read(box.dataset.ground ?? '') as Streets | null;
  if (!ground?.places) throw new Error(`there is no record of streets called ${box.dataset.ground}`);
  const onRecord = (item: HTMLElement) => {
    const id = item.dataset.place ?? '';
    return Object.hasOwn(ground.places, id) ? ground.places[id] : undefined;
  };
  if (!items.some((item) => onRecord(item)?.at)) {
    throw new Error('no place of the list is on record');
  }

  const rest = items.length > FEW + REST ? items.slice(FEW) : [];
  const chosen = (item: HTMLElement) => String(page.state.values()[pick]) === item.dataset.place;
  items.forEach((item, index) => {
    const place = onRecord(item);
    if (!rest.includes(item)) numberItem(item, String(index + 1));
    if (!place) fault(`map: ${item.dataset.place} is not on record`);
    if (!place?.at) {
      item.append(html('p', { class: 'dobby-unsure' }, phrase('Not on the map: where it is was not found')));
    }
    item.classList.toggle('dobby-about', Boolean(place?.about));
    pressToChoose(item, () => page.set({ [pick]: item.dataset.place }));
  });
  if (rest.length) list.after(theOthers(rest));

  const asPlace = (item: HTMLElement, index: number): Place => ({
    ...onRecord(item),
    id: item.dataset.place ?? '',
    name: nameOf(item),
    number: index + 1,
    on: chosen(item),
    small: rest.includes(item),
    note: all('[data-note]', item).find((each) => !each.closest('[hidden]'))?.dataset.note,
  });
  const ways = Object.values(ground.places).flatMap(({ walk }) => walk ? [walk] : []);
  const from = ground.places.from?.at ?? ways[0]?.[0];
  const { from: name = '' } = box.dataset;
  if (ways.length && !name) fault('map: nothing says where its ways begin. Name the place in data-from');
  const start: Place[] = from ? [{ id: 'from', name, at: from }] : [];
  const drawn = map(box, {
    ground,
    places: () => [...start, ...items.map(asPlace)],
    pick: (id) => page.set({ [pick]: id }),
    label: phrase(
      'Map of # places. Arrow keys go from one to the next. The list says the same in words.',
      items.length),
  });
  page.on(() => {
    for (const item of items) showChosen(item, chosen(item));
    drawn.again();
  });
}

const nameOf = (item: HTMLElement): string => item.querySelector('h3')?.textContent?.trim() ?? '';

/** Those that got no number, behind one press, with a field to find one. */
function theOthers(rest: HTMLElement[]): HTMLElement {
  const words = phrase('Find a name');
  const find = html('input', {
    type: 'search', placeholder: words, 'aria-label': words,
    oninput: () => {
      const wantedWords = find.value.trim().toLocaleLowerCase();
      for (const item of rest) {
        item.hidden = !item.textContent?.toLocaleLowerCase().includes(wantedWords);
      }
    },
  });
  return html('details', { class: 'dobby-more' },
    html('summary', {}, phrase('The other #', rest.length)), find, html('ol', { class: 'dobby-places' }, rest));
}
