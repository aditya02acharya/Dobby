import { all, html } from './dom.ts';
import { onPhone } from './phone.ts';
import { phrase } from './phrases.ts';

const SHEET = 794; // the width of A4 in CSS pixels
const ICON = 40; // pixels on paper. A smaller drawing stands in a line like a word
const CONTROLS = 'a, button, input, select, textarea, label, summary, [data-c], [data-why]';

/** A sheet that is written as `whole` keeps its layout on a phone if it has one, and is made as
 *  small as the window until somebody comes closer. One that is only text flows. */
export function fitPaper(): void {
  const sheets = all('main.dobby-paper.dobby-whole');
  if (!sheets.length) return;
  let isLarge = false;
  let fittedAt = 0;
  const root = document.documentElement;
  const button = html('button', { class: 'dobby-box', onclick: () => press() });
  const bar = html('div', { class: 'dobby-nearer dobby-noprint' }, button);

  const small = () => Math.min(1, (root.clientWidth - 36) / SHEET);
  const size = () => {
    root.style.setProperty('--fit', String(isLarge ? 1 : small()));
    root.classList.toggle('dobby-closer', isLarge);
    button.textContent = phrase(isLarge ? 'All of it' : 'Closer');
  };
  const fit = () => {
    fittedAt = root.clientWidth;
    const isPhone = onPhone();
    // Looked at with its layout: what stands side by side in it may be one below the other here. And
    // made small, because a phone zooms out as soon as something is wider than it is.
    const scale = small();
    root.style.setProperty('--fit', String(scale));
    for (const sheet of sheets) sheet.classList.toggle('dobby-kept', isPhone);
    const kept = isPhone ? sheets.filter((sheet) => hasLayout(sheet, ICON * scale) || !fits(sheet)) : [];
    for (const sheet of sheets) sheet.classList.toggle('dobby-kept', kept.includes(sheet));
    if (!kept[0]) {
      isLarge = false;
      bar.remove();
    } else if (bar.nextElementSibling !== kept[0]) kept[0].before(bar);
    size();
  };
  /** Comes closer or goes back, and what was at this point of the window stays there. */
  const change = (to: boolean, sheet: HTMLElement, x: number, y: number) => {
    const before = sheet.getBoundingClientRect();
    const [across, down] = [(x - before.left) / before.width, (y - before.top) / before.height];
    isLarge = to;
    size();
    const now = sheet.getBoundingClientRect();
    // From near the body is scrolled: were the window, a phone would zoom out to show all of its width.
    (to ? document.body : root).scrollBy(
      now.left + across * now.width - x, now.top + down * now.height - y);
  };
  const press = () => {
    const kept = sheets.filter((sheet) => sheet.matches('.dobby-kept'));
    const middle = innerHeight / 2;
    const seen = kept.find((sheet) => sheet.getBoundingClientRect().bottom > middle) ?? kept.at(-1);
    if (!seen) return;
    const { left, top } = seen.getBoundingClientRect();
    if (isLarge) change(false, seen, innerWidth / 2, middle);
    else change(true, seen, left, top);
  };
  for (const sheet of sheets) {
    sheet.addEventListener('click', ({ target, clientX, clientY }) => {
      if (isLarge || !sheet.matches('.dobby-kept') || (target as Element).closest(CONTROLS)) return;
      change(true, sheet, clientX, clientY);
    });
  }
  fit();
  addEventListener('load', fit); // by now pictures have their size, and scripts of the page have drawn
  addEventListener('resize', () => {
    if (root.clientWidth !== fittedAt) fit(); // a phone shows and hides its bars while one scrolls
  });
}

/** Whether something on the sheet has a place of its own that it would lose. */
const hasLayout = (sheet: HTMLElement, icon: number): boolean =>
  all('*:not(svg *, .dobby-sr)', sheet).some((element) => hasItsPlace(element, icon));

/** Whether the sheet needs no more room than the window has, once it flows. */
function fits(sheet: HTMLElement): boolean {
  sheet.classList.remove('dobby-kept');
  return sheet.scrollWidth <= sheet.clientWidth;
}

function hasItsPlace(element: Element, icon: number): boolean {
  const { width, height } = element.getBoundingClientRect();
  if (!width || !height) return false;
  if (element.matches('svg, img, canvas')) return Math.max(width, height) > icon;
  const { display, position, float, columnCount } = getComputedStyle(element);
  if (position === 'absolute' || float !== 'none' || Number(columnCount) > 1) return true;
  if (display === 'inline-block' && Math.min(width, height) > icon) return true;
  return /grid|flex/.test(display) && standsAbreast([...element.children]);
}

function standsAbreast(children: Element[]): boolean {
  const boxes = children.map((child) => child.getBoundingClientRect()).filter(({ width }) => width);
  return boxes.some(({ top }, index) => index > 0 && top < (boxes[index - 1]?.bottom ?? 0) - 1);
}

/** What is folded away on a screen stands on paper, apart from a long list of the rest. */
export function unfoldForPaper(): void {
  let opened: HTMLDetailsElement[] = [];
  addEventListener('beforeprint', () => {
    opened = all<HTMLDetailsElement>('details:not([open], .dobby-more)');
    for (const each of opened) each.open = true;
  });
  addEventListener('afterprint', () => {
    for (const each of opened) each.open = false;
  });
}
