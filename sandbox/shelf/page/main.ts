// Dobby's shelf for a page. A page is ordinary HTML: this gives it one state, sources, a map,
// charts and the ways out of the sealed frame. It never decides what the page looks like.
import { drawAcross } from './across.ts';
import { fromAddress } from './address.ts';
import { all, html, make, read, wanted } from './dom.ts';
import { drawing } from './drawing.ts';
import { faults, part } from './faults.ts';
import { asFieldsHaveThem, firstValues, listenToFields } from './fields.ts';
import { drawLinks } from './links/links.ts';
import { drawMap } from './map/list.ts';
import { map } from './map/map.ts';
import { markdown } from './markdown.ts';
import { number } from './numbers.ts';
import { copy, copyPicture, framed, photograph, save, say, wordsToCopy } from './outside.ts';
import { Page } from './page.ts';
import { look } from './checks/look.ts';
import { fitPaper, unfoldForPaper } from './paper.ts';
import { onPhone } from './phone.ts';
import { leftInEnglish, phrase } from './phrases.ts';
import { plot } from './plot.ts';
import { addSteppers, shownBy } from './saying.ts';
import { showSources } from './sources.ts';
import { tell } from './telling.ts';

const page = new Page();
const { state, set, on } = page;

const FIGURES = [
  ['data-map', drawMap],
  ['data-links', drawLinks],
  ['data-chart', drawAcross],
] as const;

function start(): void {
  page.data = part('data', () => read('data'));
  state.begin(firstValues(), framed ? {} : asFieldsHaveThem(fromAddress(location.hash)));
  listenToFields(set);
  addSteppers(state, set);
  for (const button of all('[data-copy]')) {
    part('data-copy', () => wanted(button.dataset.copy, 'data-copy'));
    phrase('Copied'); // so that one which is missing is known before the button is pressed
  }
  state.work(); // the figures look at what is chosen
  for (const [attribute, draw] of FIGURES) {
    for (const box of all(`figure[${attribute}]`)) {
      const drawn = part(attribute, () => {
        draw(box, page);
        return true;
      });
      if (!drawn) box.remove();
    }
  }
  page.begin();
  part('sources', showSources);
  fitPaper();
  unfoldForPaper();
}

function press(event: MouseEvent): void {
  const within = (selector: string) => (event.target as Element).closest<HTMLElement>(selector);
  const link = within('a[href]')?.getAttribute('href');
  if (link && framed && !link.startsWith('#')) {
    event.preventDefault();
    say({ kind: 'go', address: link });
  }
  const sentence = within('[data-show]');
  const to = sentence && shownBy(sentence);
  if (to) {
    set(to);
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    // On a phone the thing stands above or below the words, and may be out of sight.
    if (onPhone()) {
      document.querySelector('.dobby-stay')?.scrollIntoView({ block: 'center', behavior: calm ? 'auto' : 'smooth' });
    }
  }
  const right = within('[data-keep]')?.dataset.keep?.trim().split(/\s+/);
  if (right) set(Object.fromEntries(right.map((name) => [name, state.values()[name]])));
  if (within('[data-print]')) print();
  const button = within('[data-copy]');
  const words = button && document.querySelector<HTMLElement>(button.dataset.copy ?? '');
  if (words) void copy(wordsToCopy(words), button);
}

if (framed) document.documentElement.classList.add('dobby-framed');
addEventListener('DOMContentLoaded', start);
addEventListener('click', press);

/** What a script of the page may use. */
const dobby = {
  now: state.now,
  values: () => state.values(),
  changed: state.changed as ReadonlySet<string>,
  set,
  on,
  read,
  html,
  make,
  drawing,
  map,
  plot,
  number,
  tell,
  copy,
  copyPicture,
  save,
  photograph,
  markdown,
  /** What is wrong with the page as it stands now, in this window. */
  get faults(): string[] {
    const seen = look();
    return [...faults, ...seen];
  },
  /** Words of the shelf on this page that are not in its language. */
  get english(): string[] {
    return [...leftInEnglish];
  },
};
Object.assign(window, { dobby });
export type Dobby = typeof dobby;
