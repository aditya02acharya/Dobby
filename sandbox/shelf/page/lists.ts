/** What a reader sees before each `li` of a list, as a list may begin anywhere or count down. */
export function marksOf(list: Element): Map<Element, string> {
  const items = [...list.children].filter((child): child is HTMLLIElement =>
    child instanceof HTMLLIElement && !child.matches('[hidden], .dobby-broken'));
  if (!(list instanceof HTMLOListElement)) return new Map(items.map((item) => [item, '-']));
  const step = list.reversed ? -1 : 1;
  let next = list.hasAttribute('start') || !list.reversed ? list.start : items.length;
  return new Map(items.map((item) => {
    if (item.hasAttribute('value')) next = item.value;
    next += step;
    return [item, `${next - step}.`];
  }));
}
