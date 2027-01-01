// What stands in the page and what it rests on. `data-c="c1 c2"` names claims: the page shows a
// small number and opens the source. `data-why` says how a figure was worked out.
import { all, html, read } from './dom.ts';
import { fault } from './faults.ts';
import { hasBlocks } from './markdown.ts';
import { framed, say } from './outside.ts';
import { phrase } from './phrases.ts';

interface Source {
  says: string;
  who?: string;
  read?: string;
  wrong?: string;
}

const MARKED = 'main :is([data-c], [data-why])';
const ANSWER_WITHIN = 250; // milliseconds that the app has to say that it shows a source itself

const idsOf = (words: HTMLElement): string[] => (words.dataset.c ?? '').split(/\s+/).filter(Boolean);

export function showSources(): void {
  const known: Record<string, Source> = Object.assign(Object.create(null), read('sources'));
  const order: string[] = [];
  const main = document.querySelector<HTMLElement>('main');
  if (!main) return;
  const onPaper = main.classList.contains('dobby-paper');

  const mark = (words: HTMLElement) => {
    if (words.hasAttribute('role')) return;
    words.tabIndex = 0;
    words.setAttribute('role', 'button');
    for (const id of idsOf(words)) {
      if (!known[id]) fault(`source ${id}: not on record`);
      else if (!order.includes(id)) order.push(id);
    }
    if (words.localName === 'output' && !words.querySelector('.dobby-v')) {
      // Its figure changes, and the number beside it stays.
      words.replaceChildren(html('span', { class: 'dobby-v' }, ...words.childNodes));
    }
    const numbers = idsOf(words).filter((id) => known[id]).map((id) => order.indexOf(id) + 1);
    if (numbers.length && !onPaper) words.append(html('sup', { class: 'dobby-c' }, numbers.join(' ')));
  };
  const markAll = () => all(MARKED).map(insideCell).forEach(mark);
  markAll();
  new MutationObserver(markAll).observe(main, { childList: true, subtree: true });

  const slip = new Slip(known);
  addEventListener('click', (event) => {
    const pressed = event.target as Element;
    const words = pressed.closest<HTMLElement>(MARKED);
    if (words && !pressed.closest('a[href]')) open(words, slip);
    else if (!pressed.closest('.dobby-slip')) slip.shut();
  });
  addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && slip.isOpen) {
      event.preventDefault(); // the app would shut something of its own
      slip.shutAndReturn();
    }
    const at = event.target as HTMLElement;
    if ((event.key === 'Enter' || event.key === ' ') && at.matches?.(MARKED)) {
      event.preventDefault();
      open(at, slip);
    }
  }, true); // before the script of the preview, which hands on every Escape that is still free
  if (order.length && !framed && !onPaper) main.append(listOf(order.map((id) => known[id] as Source)));
}

/** A cell stays a cell of its table, and what is in it can be pressed. */
function insideCell(words: HTMLElement): HTMLElement {
  if (!words.matches('td, th, li')) return words;
  const within = html(hasBlocks(words) ? 'div' : 'span', {}, ...words.childNodes);
  for (const name of ['data-c', 'data-why']) {
    const value = words.getAttribute(name);
    if (value !== null) within.setAttribute(name, value);
    words.removeAttribute(name);
  }
  words.append(within);
  return within;
}

/** The app shows a claim from its records. The page does it where no app says that it did. */
function open(words: HTMLElement, slip: Slip): void {
  slip.shut();
  const ids = idsOf(words);
  if (!framed || words.dataset.why !== undefined) {
    slip.open(words);
    return;
  }
  const waiting = setTimeout(() => {
    removeEventListener('message', answered);
    slip.open(words);
  }, ANSWER_WITHIN);
  const answered = ({ source, data }: MessageEvent) => {
    if (source !== parent || data?.dobby !== 1 || data.kind !== 'claim') return;
    clearTimeout(waiting);
    removeEventListener('message', answered);
  };
  addEventListener('message', answered);
  say({ kind: 'claim', ids });
}

const quoted = ({ says, who, read: when }: Source): (Node | string)[] =>
  [html('q', {}, says), html('br'), [who, when && `${phrase('read')} ${when}`].filter(Boolean).join(', ')];

class Slip {
  readonly #known: Record<string, Source>;
  #slip: HTMLElement | null = null;
  #from: HTMLElement | null = null;

  constructor(known: Record<string, Source>) {
    this.#known = known;
  }

  get isOpen(): boolean {
    return this.#slip !== null;
  }

  shut(): void {
    this.#slip?.remove();
    this.#slip = null;
    this.#from?.classList.remove('dobby-open');
  }

  shutAndReturn(): void {
    this.shut();
    this.#from?.focus();
  }

  open(words: HTMLElement): void {
    const { why } = words.dataset;
    const sources = idsOf(words).flatMap((id) => this.#known[id] ?? []);
    if (!why && !sources.length) return;
    words.classList.add('dobby-open');
    this.#from = words;
    this.#slip = html('div', {
      class: 'dobby-slip', role: 'dialog', 'aria-label': phrase('What this rests on'), tabindex: -1,
    },
    html('dl', {},
      why ? [html('dt', {}, phrase('Worked out')), html('dd', {}, why)] : null,
      sources.map((source) => [
        html('dt', {}, phrase('Rests on')),
        html('dd', {}, quoted(source)),
        source.wrong
          ? [html('dt', {}, phrase('If wrong')), html('dd', {}, source.wrong)]
          : null,
      ])),
    html('button', { class: 'dobby-line', onclick: () => this.shutAndReturn() }, phrase('Close')));
    document.body.append(this.#slip);
    this.#place(this.#slip, words.getBoundingClientRect());
    this.#slip.focus({ preventScroll: true });
  }

  #place(slip: HTMLElement, words: DOMRect): void {
    const start = document.documentElement.dir === 'rtl' ? words.right - slip.offsetWidth : words.left;
    const most = document.documentElement.clientWidth - slip.offsetWidth - 16;
    slip.style.left = `${Math.max(12, Math.min(start, most))}px`;
    slip.style.top = `${words.bottom + scrollY + 8}px`;
  }
}

/** For a page that stands alone: all sources at its end, which is also what is printed. */
const listOf = (sources: Source[]): HTMLElement =>
  html('details', { class: 'dobby-rests' },
    html('summary', {}, phrase('What this rests on (#)', sources.length)),
    html('ol', { class: 'dobby-notes' }, sources.map((source, index) =>
      html('li', {}, html('b', {}, `${index + 1} `), quoted(source)))));
