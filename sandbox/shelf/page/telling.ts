import { html } from './dom.ts';

const live = html('div', { class: 'dobby-sr', 'aria-live': 'polite' });
let waiting: ReturnType<typeof setTimeout> | undefined;

/** Says something to somebody who does not see the page change, once it has come to rest. */
export function tell(words: string): void {
  if (!live.isConnected) document.body.append(live);
  clearTimeout(waiting);
  waiting = setTimeout(() => {
    live.textContent = words;
  }, 400);
}
