import { toAddress } from './address.ts';
import { all } from './dom.ts';
import { part } from './faults.ts';
import { showInFields } from './fields.ts';
import { spoken } from './markdown.ts';
import { framed } from './outside.ts';
import { showPressed, showWords } from './saying.ts';
import { State, type Values } from './state.ts';
import { tell } from './telling.ts';

declare const calc: ((now: Values, data: unknown) => Values) | undefined;

type Hook = (values: Values) => void;

/** The page as its parts see it: its record `data`, its state, and a way to follow it. */
export class Page {
  data: unknown = null;
  readonly state = new State((now) => {
    // Only the page itself defines `calc`, and one with nothing to work out does not.
    if (typeof calc !== 'function') return {};
    return part('calc', () => calc?.(now, this.data)) ?? {};
  });
  readonly #hooks: Hook[] = [];
  #begun = false;

  begin(): void {
    this.#begun = true;
    this.#draw();
  }

  /** Changes values as a person does, and lets everything follow. */
  readonly set = (to: Values): void => {
    const headline = headlineNow();
    this.state.set(to);
    this.#draw();
    const now = headlineNow();
    tell(now === headline ? firstFigure() : now);
    if (!framed) toAddress(this.state.kept());
  };

  /** Calls `hook` with all values, now and after each change. */
  readonly on = (hook: Hook): void => {
    this.#hooks.push(hook);
    if (this.#begun) part('drawing', () => hook(this.state.values()));
  };

  #draw(): void {
    this.state.work();
    const values = this.state.values();
    showInFields(this.state, values);
    showWords(this.state, values);
    showPressed(values);
    for (const hook of this.#hooks) part('drawing', () => hook(values));
  }
}

const said = (element: Element | null | undefined): string => (element ? spoken(element) : '');

const headlineNow = (): string => said(document.querySelector('h1'));

/** The first sentence with a figure in it that can be seen. */
const firstFigure = (): string =>
  said(all('output[name]').find((output) => output.offsetParent)?.closest('p, li, td, h2'));
