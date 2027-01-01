// The few words that the shelf adds by itself, such as "Copied". They come in the language of the
// page. Where phrases.json does not have it, they stay English, and the page may bring those that it
// needs in a block `shelf-words`.
import { read } from './dom.ts';
import { part } from './faults.ts';
import { pageLanguage } from './numbers.ts';
import phrases from './phrases.json' with { type: 'json' };

export type Phrase = keyof typeof phrases;

let own: Record<string, string> | undefined;

/** A translation that forgot the number would be read as a whole sentence. */
const isWhole = (words: Phrase, given: unknown): boolean =>
  typeof given === 'string' && /\p{L}/u.test(given) && given.includes('#') === words.includes('#');

/** The words that this page asked for so far and that are not in its language. */
export const leftInEnglish = new Set<Phrase>();

export function phrase(words: Phrase, inserted: string | number = ''): string {
  own ??= part('shelf-words', () => read('shelf-words') as Record<string, string> | null) ?? {};
  const language = pageLanguage().split('-')[0] ?? '';
  const known = phrases[words] as Record<string, string>;
  const said = isWhole(words, own[words]) ? own[words] : known[language];
  if (!said && language !== 'en') leftInEnglish.add(words);
  return (said || words).replace('#', () => String(inserted));
}
