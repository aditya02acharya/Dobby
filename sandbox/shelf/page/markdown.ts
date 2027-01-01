// The words of the page as Markdown, in the state it is in. The app checks, searches, compares and
// exports these words, so what a person reads on the page and what was checked are the same.
import { all } from './dom.ts';
import { isField, wordsInField } from './fields.ts';
import { marksOf } from './lists.ts';

const NOT_WORDS = 'figure, svg, canvas, script, style, sup.dobby-c, .dobby-no, .dobby-sr, .dobby-noprint, ' +
  '.dobby-broken, [hidden]';
const NOT_BLOCKS = `aside, .dobby-slip, .dobby-notes, .dobby-rests, ${NOT_WORDS}`;
const BLOCKS = 'p, h1, h2, h3, h4, h5, h6, ul, ol, dl, dt, dd, table, blockquote, details, section, article, ' +
  'header, footer, form, fieldset, div, label, summary, pre';

export const markdown = (): string =>
  all('main').flatMap(blocksIn).filter(Boolean).join('\n\n');

/** One sentence of the page as somebody would read it out. */
export const spoken = (element: Element): string =>
  inline(element).replace(/\[\^[^\]]+\]|\*+/g, '');

export const hasBlocks = (element: Element): boolean =>
  [...element.children].some((child) => child.matches(BLOCKS));

/** The blocks of a part, and as words what stands between them. */
function* partsOf(where: Element): Generator<Element | string> {
  let between: Node[] = [];
  for (const node of where.childNodes) {
    if (!(node instanceof Element)) between.push(node);
    else if (node.matches(NOT_BLOCKS)) continue;
    else if (node.matches(BLOCKS)) {
      yield tidy(wordsIn(where, between));
      between = [];
      yield node;
    } else between.push(node);
  }
  yield tidy(wordsIn(where, between));
}

function blocksIn(where: Element): string[] {
  const blocks: string[] = [];
  for (const block of partsOf(where)) {
    if (typeof block === 'string') {
      if (block) blocks.push(block);
      continue;
    }
    const heading = /^h([1-6])$/.exec(block.localName);
    if (heading) blocks.push(`${'#'.repeat(Number(heading[1]))} ${inline(block)}`);
    else if (block.matches('ul, ol')) blocks.push(resting(block, listIn(block)));
    else if (block.localName === 'table') blocks.push(...tableIn(block as HTMLTableElement));
    else if (block.localName === 'pre') blocks.push(`\`\`\`\n${block.textContent?.trim()}\n\`\`\``);
    else if (block.matches('blockquote, .dobby-unsure')) blocks.push(`> ${inline(block)}`);
    else if (block.matches('label') && block.querySelector('[type=checkbox]')) {
      const line = `- ${inline(block)}`;
      if (blocks.at(-1)?.startsWith('- ')) blocks.push(`${blocks.pop()}\n${line}`);
      else blocks.push(line);
    } else if (block.matches('p, label, summary') || !hasBlocks(block)) blocks.push(inline(block));
    else {
      const within = blocksIn(block);
      blocks.push(...within.slice(0, -1), resting(block, within.at(-1) ?? ''));
    }
  }
  return blocks.filter(Boolean);
}

function listIn(list: Element, inwards = ''): string {
  const items = [...list.children].filter((item) => !item.matches(NOT_WORDS));
  const marks = marksOf(list);
  return items.map((item) => {
    const mark = marks.get(item) ?? '-';
    const further = [...item.children]
      .filter((child) => child.matches('ul, ol') && !child.matches(NOT_WORDS))
      .map((child) => `\n${listIn(child, `${inwards}   `)}`);
    return `${inwards}${mark} ${hasBlocks(item) ? sentences(item) : inline(item)}${further.join('')}`;
  }).join('\n');
}

/** An item with a heading and paragraphs in it, on one line. */
function sentences(item: Element): string {
  const words: string[] = [];
  for (const each of partsOf(item)) {
    if (typeof each === 'string') words.push(each);
    else if (/^h[1-6]$/.test(each.localName)) words.push(`**${inline(each)}**`);
    else if (!each.matches('ul, ol')) words.push(hasBlocks(each) ? sentences(each) : inline(each));
  }
  return resting(item, words
    .filter(Boolean)
    .map((said, index, all_) => (index < all_.length - 1 && !/[.!?]$/.test(said) ? `${said}.` : said))
    .join(' '));
}

function tableIn(table: HTMLTableElement): string[] {
  const rows = [...table.rows].filter((row) => !row.closest('[hidden], .dobby-broken')).map((row) =>
    [...row.cells].filter((cell) => !cell.hidden).flatMap((cell) =>
      [inline(cell).replaceAll('|', '\\|'), ...Array<string>(cell.colSpan - 1).fill('')]));
  const [head, ...body] = rows;
  if (!head) return [];
  const lines = [head, head.map(() => '---'), ...body].map((cells) => `| ${cells.join(' | ')} |`);
  return [resting(table, table.caption ? inline(table.caption) : ''), lines.join('\n')];
}

const claimsOf = (element: Element): string =>
  (element.getAttribute('data-c') ?? '').split(/\s+/).filter(Boolean).map((id) => `[^${id}]`).join('');

/** Words with the claims that their element rests on. */
const resting = (element: Element, words: string): string => words + claimsOf(element);

const tidy = (words: string): string => words.replace(/\s+/g, ' ').trim();

const inline = (element: Element): string => resting(element, tidy(wordsIn(element, element.childNodes)));

function wordsIn(element: Element, nodes: Iterable<Node>): string {
  const apart = getComputedStyle(element).display === 'grid';
  let words = '';
  let before: Node | undefined;
  for (const child of nodes) {
    const next = wordsOf(child);
    // Two cells of a grid have no space between them in the source.
    const bothElements = before instanceof Element && child instanceof Element;
    words += apart && bothElements && next.trim() && words.trim() ? `, ${next}` : next;
    if (next.trim() || !(child instanceof Element)) before = child;
  }
  return words;
}

function wordsOf(node: Node): string {
  if (node instanceof Text) return node.data;
  if (!(node instanceof HTMLElement)) return '';
  if (isField(node)) return wordsInField(node);
  if (node.localName === 'br') return ' ';
  if (node.matches(NOT_WORDS) || node.matches('button:not([data-show])')) return '';
  return resting(node, decorated(node, wordsIn(node, node.childNodes)));
}

function decorated(element: HTMLElement, words: string): string {
  const plain = words.trim();
  if (!plain) return words;
  // Spaces stand outside of the marks, or they are no marks.
  const around = (marked: string) => words.replace(plain, () => marked);
  if (element.matches('b, strong') && !element.matches('.dobby-v')) return around(`**${plain}**`);
  if (element.matches('em, i')) return around(`*${plain}*`);
  const address = element.getAttribute('href');
  if (address && !/^(tel:|#)/.test(address)) return around(`[${plain}](${address})`);
  return words;
}
