import { all } from '../dom.ts';

/** Every piece of text that can be seen, with the element that it stands in. */
export function* textsIn(where: Element): Generator<[Element, Text]> {
  const walk = document.createTreeWalker(where, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const text = walk.currentNode as Text;
    const element = text.parentElement;
    if (!element || !/[\p{L}\p{N}]/u.test(text.data)) continue;
    if (element.closest('.dobby-sr, title, desc, defs, script, style')) continue;
    if (element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) yield [element, text];
  }
}

export const parts = (): HTMLElement[] => all(':is(main, aside)');

/** “first”, “second” and 3 more. */
export function listed(words: Iterable<string>): string {
  const each = [...new Set([...words].map((one) => one.trim().replace(/\s+/g, ' ')))].filter(Boolean)
    .map((one) => `“${one.length > 40 ? `${one.slice(0, 39)}…` : one}”`);
  if (each.length > 3) return `${each.slice(0, 3).join(', ')} and ${each.length - 3} more`;
  return each.join(', ');
}
