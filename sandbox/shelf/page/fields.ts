// The fields of a page: what they say sets its values, and they show what is set.
import { all } from './dom.ts';
import { clamp, lastStep, stepped } from './numbers.ts';
import type { State, Values } from './state.ts';

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

const FIELDS = ':is(main, aside) :is(input, select, textarea)[name]';

const NO_WORDS = '[type=checkbox], [type=radio], [type=range], [type=file], [type=hidden], [type=password]';

export const fields = (): Field[] => all<Field>(FIELDS);

export const inputCalled = (name: string): HTMLInputElement | undefined =>
  fields().find((each): each is HTMLInputElement => each.name === name && 'min' in each);

export const isField = (element: Element): element is Field =>
  element.matches('input, select, textarea');

const isNumber = (field: Field): field is HTMLInputElement =>
  field.type === 'range' || field.type === 'number';

/** What somebody reads in a field. */
export function wordsInField(field: Field): string {
  if (field instanceof HTMLSelectElement) return field.selectedOptions[0]?.text ?? '';
  return field.matches(NO_WORDS) ? '' : field.value;
}

/** A field that waits for a figure. Until it has one that it can have, its value is null, so that no
 *  result stands beside a figure that nobody gave. */
export const beginsEmpty = (field: HTMLInputElement): boolean =>
  field.type === 'number' && field.defaultValue === '';

/** What the page was written with. A browser may have filled in what somebody typed before. */
function written(field: Field): unknown {
  if (field instanceof HTMLSelectElement) {
    return ([...field.options].find((each) => each.defaultSelected) ?? field.options[0])?.value;
  }
  if (field.type === 'checkbox') return (field as HTMLInputElement).defaultChecked;
  if (isNumber(field)) return beginsEmpty(field) ? null : Number(field.defaultValue || field.value);
  return field.defaultValue;
}

export function firstValues(): Values {
  const values: Values = {};
  for (const field of fields()) {
    if (field.type !== 'radio') values[field.name] = written(field);
    else if ((field as HTMLInputElement).defaultChecked) values[field.name] = field.value;
    else values[field.name] ??= '';
  }
  return values;
}

/** The lowest and the highest figure that a field takes. */
export const limitsOf = ({ min, max }: HTMLInputElement): [low: number, high: number] =>
  [min === '' ? -Infinity : Number(min), max === '' ? Infinity : Number(max)];

/** How far the figures of a field are apart, or 0 where it takes every one in between. */
export const stepOf = ({ type, step }: HTMLInputElement): number =>
  Number(step || (type === 'range' ? 1 : 0)) || 0;

/** The nearest figure that a field can have: within its limits, and on one of its steps. */
export function nearestIn(field: HTMLInputElement, value: number): number {
  const [low, high] = limitsOf(field);
  const inside = clamp(value, low, high);
  const step = stepOf(field);
  if (!step) return inside;
  const first = field.min === '' ? Number(field.defaultValue) : low;
  return stepped(Math.min(inside, lastStep(first, high, step)), step, first);
}

/** What a person has just put in, or nothing while a figure is half typed or the field cannot have
 *  it: a page would show it beside the results of another one. */
function entered(field: Field): unknown {
  if (field.type === 'checkbox') return (field as HTMLInputElement).checked;
  if (!isNumber(field)) return field.value;
  const value = field.valueAsNumber;
  const isOne = Math.abs(value - nearestIn(field, value)) <= stepOf(field) * 1e-6;
  if (isOne) return value;
  return beginsEmpty(field) ? null : undefined;
}

/** Values that were kept, as the fields can have them. The page may have changed since, and anybody
 *  can write into an address. What belongs to no field stays: it was picked. */
export function asFieldsHaveThem(kept: Values): Values {
  return Object.fromEntries(Object.entries(kept).flatMap(([name, value]) => {
    const group = fields().filter((field) => field.name === name);
    const [field] = group;
    if (field && isNumber(field)) {
      return typeof value === 'number' ? [[name, nearestIn(field, value)]] : [];
    }
    return !field || canHave(field, group, value) ? [[name, value]] : [];
  }));
}

function canHave(field: Field, group: Field[], value: unknown): boolean {
  if (field.type === 'checkbox') return typeof value === 'boolean';
  if (field instanceof HTMLSelectElement) return [...field.options].some((each) => each.value === value);
  return field.type === 'radio' ? group.some((each) => each.value === value) : typeof value === 'string';
}

let typing: Field | undefined; // while the page follows what is typed, the field keeps it as it is

export function listenToFields(state: State, set: (to: Values) => void): void {
  for (const field of fields()) {
    field.addEventListener('input', () => {
      const value = entered(field);
      if (value === undefined) return;
      typing = field;
      try {
        set({ [field.name]: value });
      } finally {
        typing = undefined;
      }
    });
    // Whoever leaves a field reads in it the figure that the page counts with.
    field.addEventListener('change', () => {
      if (entered(field) !== undefined || !isNumber(field)) return;
      if (Number.isNaN(field.valueAsNumber)) field.value = String(state.now[field.name]);
      else set({ [field.name]: nearestIn(field, field.valueAsNumber) });
    });
  }
}

export function showInFields(state: State, values: Values): void {
  for (const field of fields()) {
    const value = values[field.name];
    if (field.type === 'checkbox') (field as HTMLInputElement).checked = Boolean(value);
    else if (field.type === 'radio') {
      (field as HTMLInputElement).checked = String(value) === field.value;
    } else if (field !== typing && String(isNumber(field) ? field.valueAsNumber : field.value) !== String(value)) {
      field.value = String(value ?? '');
    }
    field.classList.toggle('set', state.changed.has(field.name));
  }
}
