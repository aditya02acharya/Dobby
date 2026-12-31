// The words of a page in the state it is in: which of them stand there, and with which figures.
import { all, html } from './dom.ts';
import { fault, part } from './faults.ts';
import { inputCalled, limitsOf } from './fields.ts';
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
    output.classList.toggle('set', state.changed.has(name));
    if (isThere(value)) {
      const { plain, places } = output.dataset;
      const words = plain === undefined ? number(value, clamp(Number(places) || 0, 0, 20)) : String(value);
      const place = output.querySelector('.v') ?? output;
      if (place.textContent !== words) place.textContent = words;
    } else if (!output.closest('[hidden]')) {
      fault(`output ${name}: no value`);
      broken.add(output.closest(SENTENCE) ?? output);
    }
  }
  for (const each of all('.broken')) if (!broken.has(each)) each.classList.remove('broken');
  for (const each of broken) each.classList.add('broken');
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
        set({ [name]: stepped(clamp(Number(state.now[name]) + step, ...limitsOf(field)), 1e-6) });
      output.classList.add('blank');
      output.replaceChildren(
        html('button', { class: 'by', 'aria-label': phrase('Less'), onclick: go(-by) }, '−'),
        html('b', { class: 'v' }),
        output.dataset.unit ?? '',
        html('button', { class: 'by', 'aria-label': phrase('More'), onclick: go(by) }, '+'),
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
    const holdsNow = to && Object.entries(to).every(([name, x]) => String(values[name]) === String(x));
    button.setAttribute('aria-pressed', String(Boolean(holdsNow)));
  }
}
