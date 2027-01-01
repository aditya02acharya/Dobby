// What a list has in common that a drawing belongs to: numbers, and items that can be chosen.
import { html } from './dom.ts';

/** The value that says which item of a list is chosen. */
export function pickOf(list: HTMLElement): string {
  if (!list.dataset.pick) throw new Error(`the list #${list.id} needs data-pick`);
  return list.dataset.pick;
}

/** Two drawings may belong to one list, and its items have one number each. */
export function numberItem(item: HTMLElement, number: string): void {
  if (item.firstElementChild?.matches('.dobby-no')) return;
  item.prepend(html('span', { class: 'dobby-no', 'aria-hidden': 'true' }, number));
}

/** An item is chosen by a press, or with the Enter key. */
export function pressToChoose(item: HTMLElement, choose: () => void): void {
  item.tabIndex = 0;
  item.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && event.target === item) choose();
  });
  item.addEventListener('click', (event) => {
    const inside = (event.target as Element).closest('a, button, input, select, [data-c], [data-why]');
    if (!inside) choose();
  });
}

export function showChosen(item: HTMLElement, isChosen: boolean): void {
  item.classList.toggle('dobby-on', isChosen);
  if (isChosen) item.setAttribute('aria-current', 'true');
  else item.removeAttribute('aria-current');
}
