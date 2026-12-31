import { all } from './dom.ts';

const SHEET = 794; // the width of A4 in CSS pixels

/** A sheet that keeps its layout is made smaller where the window is narrower than the paper. */
export function fitPaper(): void {
  const fit = () => {
    const room = document.documentElement.clientWidth - 36;
    document.documentElement.style.setProperty('--fit', String(Math.min(1, room / SHEET)));
  };
  fit();
  addEventListener('resize', fit);
}

/** What is folded away on a screen stands on paper, apart from a long list of the rest. */
export function unfoldForPaper(): void {
  let opened: HTMLDetailsElement[] = [];
  addEventListener('beforeprint', () => {
    opened = all<HTMLDetailsElement>('details:not([open], .more)');
    for (const each of opened) each.open = true;
  });
  addEventListener('afterprint', () => {
    for (const each of opened) each.open = false;
  });
}
