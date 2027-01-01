type Setting = string | number | boolean | null | undefined | ((event: never) => void);
export type Settings = Record<string, Setting>;
export type Child = Node | string | null | undefined | false | readonly Child[];

export const all = <Found extends Element = HTMLElement>(
  selector: string,
  where: ParentNode = document,
): Found[] => [...where.querySelectorAll<Found>(selector)];

/** The one part of the page that an attribute speaks of. */
export function wanted(selector: string | undefined, attribute: string): HTMLElement {
  const found = selector ? document.querySelector<HTMLElement>(selector) : null;
  if (!found) throw new Error(`${attribute} speaks of ${selector || 'nothing'}, which is not here`);
  return found;
}

/** A record or a block of the page: `<script type="application/json" id="…">`. */
export const read = (id: string): unknown =>
  JSON.parse(document.getElementById(id)?.textContent || 'null');

function filled<Made extends Element>(made: Made, settings: Settings, children: Child[]): Made {
  for (const [name, value] of Object.entries(settings)) {
    if (typeof value === 'function') made.addEventListener(name.slice(2), value as EventListener);
    else if (value === true) made.setAttribute(name, '');
    else if (value !== null && value !== undefined && value !== false) {
      made.setAttribute(name, String(value));
    }
  }
  const nodes = (children as unknown[]).flat(9) as (Node | string | null | undefined | false)[];
  made.append(...nodes.filter((child) => child !== null && child !== undefined && child !== false));
  return made;
}

/** An element: `html('button', { class: 'dobby-box', onclick: go }, 'Go')`. */
export const html = <Tag extends keyof HTMLElementTagNameMap>(
  tag: Tag,
  settings: Settings = {},
  ...children: Child[]
): HTMLElementTagNameMap[Tag] => filled(document.createElement(tag), settings, children);

/** The same for a drawing. One that is given no number would be drawn wrong, and nobody told. */
export const make = <Tag extends keyof SVGElementTagNameMap>(
  tag: Tag,
  settings: Settings = {},
  ...children: Child[]
): SVGElementTagNameMap[Tag] => {
  for (const [name, value] of Object.entries(settings)) {
    const isWrong = typeof value === 'number'
      ? !Number.isFinite(value) : name === 'd' && /NaN|Infinity|undefined/.test(String(value));
    if (isWrong) throw new Error(`“${name}” of a ${tag} is no number`);
  }
  return filled(document.createElementNS('http://www.w3.org/2000/svg', tag), settings, children);
};
