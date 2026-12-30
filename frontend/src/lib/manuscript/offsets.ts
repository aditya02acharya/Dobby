import { decodeNamedCharacterReference } from "decode-named-character-reference";

const REFERENCE = /^&(?:#x([0-9a-f]{1,6})|#(\d{1,7})|([a-z][a-z0-9]{1,31}));/i;

function decode(reference: RegExpExecArray): string | false {
  const [, hex, decimal, name] = reference;
  if (name) return decodeNamedCharacterReference(name);
  const code = hex ? Number.parseInt(hex, 16) : Number(decimal);
  return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : "�";
}

/**
 * Finds where each character of a parsed text node came from in the Markdown source.
 *
 * The two differ where the source has a backslash escape, a character reference such as `&amp;`, or
 * the start of a continued line in a list or a quotation, none of which appear in the node's value.
 * Returns one offset for each UTF-16 unit of `value`, and the end offset as the last item.
 */
export function sourceOffsets(source: string, start: number, end: number, value: string): number[] {
  const offsets: number[] = [];
  let at = start;
  while (offsets.length < value.length) {
    const wanted = value[offsets.length]!;
    const reference = source[at] === "&" ? REFERENCE.exec(source.slice(at, at + 40)) : null;
    const decoded = reference ? decode(reference) : false;
    if (reference && decoded && value.startsWith(decoded, offsets.length)) {
      for (let unit = 0; unit < decoded.length; unit += 1) offsets.push(at);
      at += reference[0].length;
      continue;
    }
    // Anything the value does not have was syntax. Stop at the end rather than run past the node.
    while (at < end && source[at] !== wanted) at += 1;
    if (source[at] === "\\" && wanted === "\\" && source[at + 1] === "\\") at += 1;
    offsets.push(Math.min(at, end));
    at += 1;
  }
  offsets.push(Math.min(at, end));
  return offsets;
}
