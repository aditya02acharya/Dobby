// The words of a page in the state it is in: which of them stand there, and with which figures.
import { all, html } from './dom.ts';
import { fault, part } from './faults.ts';
import { inputCalled, nearestIn } from './fields.ts';
import { clamp, number, stepped } from './numbers.ts';
import { phrase } from './phrases.ts';
import { holds, unknownIn } from './rules.ts';
import type { State, Values } from './state.ts';

/** What is left out as a whole when a value in it is missing: half a sentence says something else. */
const SENTENCE = 'p, li, h1, h2, h3, tr'; // a cell alone would move the others under a wrong heading

export function showWords(state: State, values: Values): void {
  for (const words of all('[data-when]')) {
    const rule = words.dataset.when ?? '';
    words.hidden = part('data-when', () => !holds(rule, values)) ?? true;
    for (const name of part('data-when', () => unknownIn(rule, values)) ?? []) {
      fault(`data-when: nothing gives ${name}`);
    }
  }
  showOutputs(state, values);
  for (const headline of all('h1')) {
    if (headline.childElementCount && !headline.closest('[hidden]') && !headline.innerText.trim()) {
      fault('headline: nothing stands in it for these values');
    }
  }
}

const isThere = (value: unknown): boolean =>
  ['string', 'boolean'].includes(typeof value) || Number.isFinite(value);

function showOutputs(state: State, values: Values): void {
  const broken = new Set<Element>();
  for (const output of all<HTMLOutputElement>('output[name]')) {
    const name = output.getAttribute('name') ?? '';
    const value = values[name];
    output.classList.toggle('dobby-set', state.changed.has(name));
    if (isThere(value)) {
      const { plain, places } = output.dataset;
      const words = plain === undefined ? number(value, clamp(Number(places) || 0, 0, 20)) : String(value);
      const place = output.querySelector('.dobby-v') ?? output;
      if (place.textContent !== words) place.textContent = words;
    } else if (value === null && output.dataset.step !== undefined) {
      // Its field was emptied. The buttons stay, as one of them gives it a figure again.
      const place = output.querySelector('.dobby-v');
      if (place) place.textContent = '–';
    } else if (!output.closest('[hidden]')) {
      fault(`output ${name}: no value`);
      broken.add(output.closest(SENTENCE) ?? output);
    }
  }
  for (const each of all('.dobby-broken')) if (!broken.has(each)) each.classList.remove('dobby-broken');
  for (const each of broken) each.classList.add('dobby-broken');
}

/** `<output name="rate" data-step="0.1">` gets a button on each side that sets its field. */
export function addSteppers(state: State, set: (to: Values) => void): void {
  for (const output of all<HTMLOutputElement>('output[data-step]')) {
    const name = output.getAttribute('name') ?? '';
    part(`output ${name}`, () => {
      const field = inputCalled(name);
      if (!field) throw new Error('data-step needs a field with the same name');
      const by = Number(output.dataset.step) || Number(field.step) || 1;
      const go = (step: number) => () =>
        set({ [name]: nearestIn(field, stepped(Number(state.now[name]) + step, 1e-6)) });
      output.classList.add('dobby-blank');
      output.replaceChildren(
        html('button', { class: 'dobby-by', 'aria-label': phrase('Less'), onclick: go(-by) }, '−'),
        html('b', { class: 'dobby-v' }),
        output.dataset.unit ?? '',
        html('button', { class: 'dobby-by', 'aria-label': phrase('More'), onclick: go(by) }, '+'),
      );
    });
  }
}

const shown = new WeakMap<HTMLElement, Values | null>();

/** What a sentence with `data-show` sets, or null when it is not written as JSON. */
export function shownBy(button: HTMLElement): Values | null {
  if (!shown.has(button)) {
    shown.set(
      button,
      part('data-show', () => JSON.parse(button.dataset.show ?? '') as Values | null) ?? null,
    );
  }
  return shown.get(button) ?? null;
}

export function showPressed(values: Values): void {
  for (const button of all('[data-show]')) {
    const to = shownBy(button);
    if (!to) button.toggleAttribute('disabled', true);
    const sets = Object.entries(to ?? {}).filter(([, value]) => value !== null);
    if (!sets.length) continue; // one that only sets back is no choice
    button.setAttribute('aria-pressed', String(sets.every(([name, x]) => String(values[name]) === String(x))));
  }
}
