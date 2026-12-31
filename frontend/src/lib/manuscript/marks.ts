import type { Nodes, Parents, PhrasingContent, Root } from "mdast";
import { SKIP, visit } from "unist-util-visit";
import type { ClaimMark, LockedPassage } from "@/api/contract";
import { sourceOffsets } from "./offsets";

// Elements this plugin adds. `Manuscript` says how each one is drawn.
export const CLAIM_WORDS = "claim-words";
export const CLAIM_MARKER = "claim-marker";
export const PERSON_WORDS = "person-words";
export const SPOT_WORDS = "spot-words";

export const MARKER = /\[\^c(\d+)\]/g;
/** A marker cut off while the text is still being written. */
const UNFINISHED_MARKER = /\[(?:\^(?:c\d*)?)?$/;

/** Words that a question or a note is about. `key` is the name of the place on the page. */
export interface TextSpot {
  key: string;
  start: number;
  end: number;
}

export interface MarkOptions {
  source: string;
  marks: readonly ClaimMark[];
  locked: readonly Pick<LockedPassage, "text">[];
  spots?: readonly TextSpot[];
}

interface Range {
  start: number;
  end: number;
}

/** What one character of a text node is part of. Neighbours with the same key are drawn together. */
interface Part {
  /** More than one when markers follow each other: they share the words before the first. */
  claims: readonly number[];
  person: number | null;
  spots: readonly string[];
}

interface Stretch extends Range {
  part: Part;
}

const NOTHING: Part = { claims: [], person: null, spots: [] };

/**
 * A remark plugin that finds the words behind each claim, those a person wrote and those that something is asked about.
 *
 * `ClaimMark` offsets count UTF-16 units of the Markdown source, as `node.position` does. The
 * marker `[^c12]` has no definition in the text, so the parser leaves it in the text nodes.
 */
export function remarkMarks({ source, marks, locked, spots = [] }: MarkOptions) {
  const persons = locked.flatMap(({ text }): Range[] => {
    const start = text ? source.indexOf(text) : -1;
    return start < 0 ? [] : [{ start, end: start + text.length }];
  });
  const stretches = cut(marks, persons, spots);

  return (tree: Root) => {
    let cursor = 0;
    visit(tree, (node, index, parent) => {
      if (node.type === "html") {
        replace(parent, index, [plainHtml(node.value)]);
        return SKIP;
      }
      if (node.type === "footnoteReference" && /^c\d+$/.test(node.identifier)) {
        replace(parent, index, [marker(Number(node.identifier.slice(1)))]);
        return SKIP;
      }
      if (node.type === "link") node.url = node.url.replaceAll(/(?:\[|%5B)(?:\^|%5E)c\d+(?:\]|%5D)/gi, "");
      if (node.type === "paragraph" || node.type === "heading" || node.type === "listItem") {
        tellPersonBlock(node, persons);
      }
      if (node.type !== "text" && node.type !== "inlineCode") return undefined;

      const place = locate(node, source, cursor);
      if (place) cursor = place.end;
      const offsets = place ? sourceOffsets(source, place.start, place.end, node.value) : null;
      if (node.type === "inlineCode") {
        const part = offsets ? partAt(offsets[0]!, stretches) : NOTHING;
        if (samePart(part, NOTHING)) return undefined;
        replace(parent, index, [wrap(part, [node])]);
        return SKIP;
      }
      const pieces = splitText(node.value, offsets, stretches);
      replace(parent, index, pieces);
      return [SKIP, (index ?? 0) + pieces.length];
    });
  };
}

function replace(parent: Parents | undefined, index: number | undefined, nodes: PhrasingContent[]): void {
  if (parent && index !== undefined) (parent.children as Nodes[]).splice(index, 1, ...nodes);
}

/** The parser drops positions from text next to a bare web address, so that text is searched for. */
function locate(node: Nodes & { value: string }, source: string, cursor: number): Range | null {
  const start = node.position?.start.offset;
  const end = node.position?.end.offset;
  if (start !== undefined && end !== undefined) return { start, end };
  const found = source.indexOf(node.value, cursor);
  return found < 0 ? null : { start: found, end: found + node.value.length };
}

/** HTML in a deliverable is shown as the text it is, apart from line breaks. It is never rendered. */
function plainHtml(value: string): PhrasingContent {
  return /^<br\s*\/?>$/i.test(value.trim()) ? { type: "break" } : { type: "text", value };
}

function splitText(value: string, offsets: number[] | null, stretches: readonly Stretch[]): PhrasingContent[] {
  const pieces: PhrasingContent[] = [];
  const words = (from: number, to: number) => {
    if (!offsets) {
      if (from < to) pieces.push({ type: "text", value: value.slice(from, to) });
      return;
    }
    let start = from;
    while (start < to) {
      const part = partAt(offsets[start]!, stretches);
      let end = start + 1;
      while (end < to && samePart(part, partAt(offsets[end]!, stretches))) end += 1;
      pieces.push(wrap(part, [{ type: "text", value: value.slice(start, end) }]));
      start = end;
    }
  };

  let from = 0;
  for (const match of value.matchAll(MARKER)) {
    words(from, match.index);
    pieces.push(marker(Number(match[1])));
    from = match.index + match[0].length;
  }
  const unfinished = UNFINISHED_MARKER.exec(value.slice(from));
  words(from, unfinished ? from + unfinished.index : value.length);
  return pieces;
}

/** Cuts the text where any of these begins or ends, in order. Long texts have hundreds of claims. */
function cut(marks: readonly ClaimMark[], persons: readonly Range[], spots: readonly TextSpot[]): Stretch[] {
  const edges = [...new Set([...marks, ...persons, ...spots].flatMap(({ start, end }) => [start, end]))].toSorted((a, b) => a - b);
  return edges.slice(0, -1).map((start, index) => {
    const holds = (range: Range) => range.start <= start && start < range.end;
    const person = persons.findIndex(holds);
    const claims = marks.filter(holds).map((mark) => mark.claim_number);
    return { start, end: edges[index + 1]!, part: { claims, person: person < 0 ? null : person, spots: spots.filter(holds).map(({ key }) => key) } };
  });
}

function partAt(offset: number, stretches: readonly Stretch[]): Part {
  let low = 0;
  let high = stretches.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (stretches[middle]!.end <= offset) low = middle + 1;
    else high = middle;
  }
  const found = stretches[low];
  return found && found.start <= offset ? found.part : NOTHING;
}

function samePart(a: Part, b: Part): boolean {
  if (a === b) return true;
  return a.person === b.person && a.claims.join() === b.claims.join() && a.spots.join() === b.spots.join();
}

function wrap(part: Part, children: PhrasingContent[]): PhrasingContent {
  let nodes = children;
  if (part.spots.length > 0) nodes = [element(SPOT_WORDS, { spots: part.spots.join(" ") }, nodes)];
  if (part.claims.length > 0) nodes = [element(CLAIM_WORDS, { claims: part.claims.join(" ") }, nodes)];
  if (part.person !== null) nodes = [element(PERSON_WORDS, {}, nodes)];
  return nodes[0]!;
}

function marker(claim: number): PhrasingContent {
  return element(CLAIM_MARKER, { claim }, []);
}

/** `emphasis` stands in for our own node type: remark-rehype reads `hName` and ignores the rest. */
function element(hName: string, hProperties: Record<string, number | string>, children: PhrasingContent[]): PhrasingContent {
  return { type: "emphasis", data: { hName, hProperties }, children };
}

function tellPersonBlock(node: Nodes, persons: readonly Range[]): void {
  const start = node.position?.start.offset ?? 0;
  const end = node.position?.end.offset ?? 0;
  if (persons.some((range) => range.start < end && start < range.end)) {
    node.data = { ...node.data, hProperties: { "data-person": "" } };
  }
}
