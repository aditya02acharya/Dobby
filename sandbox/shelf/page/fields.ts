// The fields of a page: what they say sets its values, and they show what is set.
import { all } from './dom.ts';
import { clamp } from './numbers.ts';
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

/** What the page was written with. A browser may have filled in what somebody typed before. */
function written(field: Field): unknown {
  if (field instanceof HTMLSelectElement) {
    return ([...field.options].find((each) => each.defaultSelected) ?? field.options[0])?.value;
  }
  if (field.type === 'checkbox') return (field as HTMLInputElement).defaultChecked;
  if (isNumber(field)) return Number(field.defaultValue || field.value);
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

/** What a person has just put in, or nothing while a figure is half typed or out of its limits. */
function entered(field: Field): unknown {
  if (field.type === 'checkbox') return (field as HTMLInputElement).checked;
  if (!isNumber(field)) return field.value;
  const [value, [low, high]] = [field.valueAsNumber, limitsOf(field)];
  return value >= low && value <= high ? value : undefined;
}

export function listenToFields(state: State, set: (to: Values) => void): void {
  for (const field of fields()) {
    field.addEventListener('input', () => {
      const value = entered(field);
      if (value !== undefined) set({ [field.name]: value });
    });
    // Whoever leaves a field reads in it the figure that the page counts with.
    field.addEventListener('change', () => {
      if (entered(field) !== undefined || !isNumber(field)) return;
      if (Number.isNaN(field.valueAsNumber)) field.value = String(state.now[field.name]);
      else set({ [field.name]: clamp(field.valueAsNumber, ...limitsOf(field)) });
    });
  }
}

export function showInFields(state: State, values: Values): void {
  for (const field of fields()) {
    const value = values[field.name];
    if (field.type === 'checkbox') (field as HTMLInputElement).checked = Boolean(value);
    else if (field.type === 'radio') {
      (field as HTMLInputElement).checked = String(value) === field.value;
    } else if (String(isNumber(field) ? field.valueAsNumber : field.value) !== String(value)) {
      field.value = String(value ?? '');
    }
    field.classList.toggle('set', state.changed.has(field.name));
  }
}
