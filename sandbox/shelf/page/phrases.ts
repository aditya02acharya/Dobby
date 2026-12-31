// The few words that the shelf adds by itself, such as "Copied". They come in the language of the
// page; for one that is not in phrases.json, the page brings them in a block `shelf-words`.
import { read } from './dom.ts';
import { part } from './faults.ts';
import { pageLanguage } from './numbers.ts';
import phrases from './phrases.json' with { type: 'json' };

export type Phrase = keyof typeof phrases;

let own: Record<string, string> | undefined;

export function phrase(words: Phrase, inserted: string | number = ''): string {
  own ??= part('shelf-words', () => read('shelf-words') as Record<string, string> | null) ?? {};
  const language = pageLanguage().split('-')[0] ?? '';
  const known = phrases[words] as Record<string, string>;
  return (own[words] ?? known[language] ?? words).replace('#', () => String(inserted));
}
