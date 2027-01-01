// The ways out of a page. In Dobby it stands in a sealed frame, so the app acts for it, and only
// after a press. A page that is opened from disk does the same by itself.
import { needsFonts, NO_FONTS } from './checks/fonts.ts';
import { all, html } from './dom.ts';
import { fault } from './faults.ts';
import { isField, wordsInField } from './fields.ts';
import { marksOf } from './lists.ts';
import { phrase } from './phrases.ts';
import { tell } from './telling.ts';

export const framed = window !== parent;

type Message =
  | { kind: 'claim'; ids: string[] }
  | { kind: 'go'; address: string }
  | { kind: 'file'; name: string; bytes: ArrayBuffer }
  | { kind: 'copy'; text: string }
  | { kind: 'copy'; picture: ArrayBuffer };

export const say = (message: Message & { id?: number }): void => parent.postMessage({ dobby: 1, ...message }, '*');

let asked = 0;

/** Whether the app did it, once it says so. An app that never answers has done nothing that we know of. */
function ask(message: Message): Promise<boolean> {
  asked -= 1; // the script of the preview counts upwards, and hears the same answers
  const id = asked;
  return new Promise((resolve) => {
    const answered = ({ source, data }: MessageEvent) => {
      if (source !== parent || data?.dobby !== 1 || data.id !== id) return;
      removeEventListener('message', answered);
      resolve(data.done === true);
    };
    addEventListener('message', answered);
    say({ id, ...message });
  });
}

const labels = new WeakMap<HTMLElement, { words: string; timer: ReturnType<typeof setTimeout> }>();

/** Says on the button itself that it is done, for a moment. */
function done(button: HTMLElement | null | undefined, words: string): void {
  tell(words);
  if (!button) return;
  const before = labels.get(button);
  clearTimeout(before?.timer);
  const own = before?.words ?? button.textContent ?? '';
  button.textContent = words;
  const timer = setTimeout(() => {
    button.textContent = own;
    labels.delete(button);
  }, 1800);
  labels.set(button, { words: own, timer });
}

/** The words of a part as a person sees them, without what only belongs to the page around them. */
export function wordsToCopy(from: HTMLElement): string {
  if (isField(from)) return wordsInField(from);
  const twin = from.cloneNode(true) as HTMLElement;
  const fields = all('*', from).filter(isField);
  all('*', twin).filter(isField).forEach((field, index) => {
    field.replaceWith(wordsInField(fields[index] ?? field)); // a copy does not know what was chosen
  });
  for (const each of all('sup.dobby-c, .dobby-no, .dobby-sr, .dobby-noprint, button:not([data-show])', twin)) each.remove();
  from.after(twin); // in its place it has its breaks and lines, and nobody sees it before it goes
  for (const list of [twin, ...all('*', twin)].filter((each) => each.matches('ul, ol'))) {
    for (const [item, mark] of marksOf(list)) {
      if (getComputedStyle(item).listStyleType !== 'none') item.prepend(`${mark} `); // a browser copies no marks
    }
  }
  const words = twin.innerText;
  twin.remove();
  return words.trim();
}

/** Copies words. The frame may do it itself in most browsers; where it may not, the app does. */
export async function copy(words: string, button?: HTMLElement | null): Promise<void> {
  const field = html('textarea', { style: 'position:fixed;opacity:0' });
  field.value = words;
  document.body.append(field);
  field.select();
  const copied = document.execCommand('copy');
  field.remove();
  button?.focus();
  if (copied || (framed && (await ask({ kind: 'copy', text: words })))) done(button, phrase('Copied'));
}

/** Copies a picture (PNG). */
export async function copyPicture(picture: Blob, button?: HTMLElement | null): Promise<void> {
  if (!framed) await navigator.clipboard.write([new ClipboardItem({ 'image/png': picture })]);
  else if (!(await ask({ kind: 'copy', picture: await picture.arrayBuffer() }))) return; // the app says why
  done(button, phrase('Copied'));
}

/** Hands over a file that the page made. */
export async function save(name: string, file: Blob, button?: HTMLElement | null): Promise<void> {
  if (framed) {
    if (!(await ask({ kind: 'file', name, bytes: await file.arrayBuffer() }))) return; // the app says why
  } else {
    const address = URL.createObjectURL(file);
    html('a', { download: name, href: address }).click();
    setTimeout(() => URL.revokeObjectURL(address), 60_000);
  }
  done(button, phrase('Saved'));
}

/** A drawing as a PNG. It is drawn by itself, so its colours have to stand in it. */
export async function photograph(svg: SVGElement, width: number, height: number): Promise<Blob> {
  if (needsFonts(svg)) fault(NO_FONTS);
  const image = new Image();
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
    new XMLSerializer().serializeToString(svg),
  )}`;
  await image.decode();
  const canvas = html('canvas', { width, height });
  canvas.getContext('2d')?.drawImage(image, 0, 0, width, height);
  return new Promise((resolve, reject) => {
    canvas.toBlob((made) => (made ? resolve(made) : reject(new Error('No picture came out.'))));
  });
}
