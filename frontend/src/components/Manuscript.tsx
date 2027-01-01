import type { Element, Root } from "hast";
import type { Components } from "hast-util-to-jsx-runtime";
import { toJsxRuntime } from "hast-util-to-jsx-runtime";
import type { ReactNode } from "react";
import { createContext, use, useMemo } from "react";
import { Fragment, jsx, jsxs } from "react/jsx-runtime";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import remarkRehype from "remark-rehype";
import { unified } from "unified";
import type { Claim, ClaimMark, LockedPassage } from "@/api/contract";
import type { TextSpot } from "@/lib/manuscript/marks";
import { CLAIM_MARKER, CLAIM_WORDS, MARKER, PERSON_WORDS, remarkMarks, SPOT_WORDS } from "@/lib/manuscript/marks";
import { DataFigure } from "./DataFigure";
import styles from "./Manuscript.module.css";
import { ClaimMarker, Claims, ClaimSays, ClaimWords } from "./ManuscriptClaims";
import type { SpotLook } from "./ManuscriptSpots";
import { SpotNotes, Spots, SpotWords } from "./ManuscriptSpots";
import { Wide } from "./Wide";
import { WordsToSend } from "./WordsToSend";

export interface ManuscriptProps {
  /** Markdown, exactly as `DeliverableContent.text` holds it. */
  text: string;
  marks?: readonly ClaimMark[];
  /** The job's claims. They decide how each underline is drawn and what its number says. */
  claims?: readonly Claim[];
  /** Passages a person wrote or approved. They are drawn in ink, with a bar and a label. */
  locked?: readonly Pick<LockedPassage, "text">[];
  /** The claim whose evidence is open. */
  currentClaim?: number | null;
  /** Claims to tint because they answer the selected clause. */
  relatedClaims?: ReadonlySet<number>;
  onClaim?: (claim: number) => void;
  /** Where there is no margin beside the text: what to say of a claim under the words it belongs to. */
  says?: (claim: Claim) => string;
  /** Places in the text that a question or a note is about. They are found again by `[data-spot~="key"]`. */
  spots?: readonly TextSpot[];
  /** How each of them is drawn now, by key. */
  looks?: ReadonlyMap<string, SpotLook>;
  /** The level of the first heading. A page has one `h1` of its own, so the default is 2. */
  headingLevel?: 2 | 3 | 4;
  /** Gives the address of a picture that the text names: `(name) => pictureUrl(job, deliverable, version, name)`. */
  pictureAddress?: (name: string) => string;
  /** Text that is still being written: in pencil, with a caret after it. */
  drafting?: boolean;
}

const Pictures = createContext<ManuscriptProps["pictureAddress"]>(undefined);
const none: readonly never[] = [];
const noLooks: ReadonlyMap<string, SpotLook> = new Map();
const noClaims: ReadonlySet<number> = new Set();

/**
 * A deliverable written in Markdown, with the words behind each claim underlined.
 *
 * Every part of a claim carries `data-claim`, so a view can find where it is on the page with
 * `[data-claim~="4"]`. The attribute holds several numbers when claims share the same words.
 * Blocks carry `data-from` and `data-to`, their place in `text`.
 * HTML in the text is shown as text. Nothing is loaded from other addresses: a picture that is not
 * stored with the deliverable is shown as its description.
 */
export function Manuscript({
  text,
  marks = none,
  claims = none,
  locked = none,
  currentClaim = null,
  relatedClaims = noClaims,
  onClaim,
  says,
  spots = none,
  looks = noLooks,
  headingLevel = 2,
  pictureAddress,
  drafting = false,
}: ManuscriptProps) {
  const body = useMemo(() => draw(text, marks, locked, spots, headingLevel, drafting), [text, marks, locked, spots, headingLevel, drafting]);
  const byNumber = useMemo(() => new Map(claims.map((claim) => [claim.number, claim])), [claims]);
  const context = useMemo(
    () => ({ claims: byNumber, current: currentClaim, related: relatedClaims, select: onClaim, says }),
    [byNumber, currentClaim, relatedClaims, onClaim, says],
  );
  return (
    <Claims value={context}>
      <Pictures value={pictureAddress}>
        <Spots value={looks}>
          <div className={styles.manuscript} dir="auto" data-drafting={drafting || undefined}>
            {body}
          </div>
        </Spots>
      </Pictures>
    </Claims>
  );
}

function draw(
  source: string,
  marks: readonly ClaimMark[],
  locked: readonly Pick<LockedPassage, "text">[],
  spots: readonly TextSpot[],
  headingLevel: number,
  drafting: boolean,
): ReactNode {
  const processor = unified()
    .use(remarkParse)
    .use(remarkGfm)
    .use(remarkMarks, { source, marks, locked, spots })
    .use(remarkRehype, { footnoteLabel: "Notes", footnoteBackContent: "Back", footnoteBackLabel: "Back to the text" })
    .use(rehypePlaces)
    .use(rehypeSays)
    .use(rehypeSpots, spots);
  const tree = processor.runSync(processor.parse(source));
  return toJsxRuntime(tree, { Fragment, jsx, jsxs, components: components(headingLevel, drafting), passNode: true });
}

function givePlace(node: Element): void {
  const from = node.position?.start.offset;
  const to = node.position?.end.offset;
  if (from !== undefined && to !== undefined) Object.assign(node.properties, { "data-from": from, "data-to": to });
}

/** Tells each block, and each item of a list, where in the source it came from. */
function rehypePlaces() {
  return (tree: Root) => {
    for (const block of tree.children) {
      if (block.type !== "element") continue;
      givePlace(block);
      if (block.tagName !== "ul" && block.tagName !== "ol") continue;
      for (const item of block.children) if (item.type === "element") givePlace(item);
    }
  };
}

const SAYS = "claim-says";

/** Leaves room after each block, and in each item of a list, for what has to be said of the claims in it. */
function rehypeSays() {
  return (tree: Root) => {
    tree.children = tree.children.flatMap((block): Root["children"] => {
      if (block.type !== "element") return [block];
      if (block.tagName === "ul" || block.tagName === "ol") {
        for (const item of block.children) if (item.type === "element") item.children.push(...roomFor(item));
        return [block];
      }
      return [block, ...roomFor(block)];
    });
  };
}

function roomFor(block: Element): Element[] {
  const claims = [...new Set(claimsIn(block))];
  return claims.length === 0 ? [] : [{ type: "element", tagName: SAYS, properties: { claims: claims.join(" ") }, children: [] }];
}

function claimsIn(node: Element): number[] {
  if (node.tagName === CLAIM_MARKER) return [Number(node.properties["claim"])];
  const named = namedBlock(node);
  if (named) return [...named.source.matchAll(MARKER)].map(([, claim]) => Number(claim));
  return node.children.flatMap((child) => (child.type === "element" ? claimsIn(child) : []));
}

const SPOT_NOTES = "spot-notes";

/**
 * Says of each place where it ends, for what comes after it, and leaves room for its note after the
 * block. A place in a chart or a code block has no words of its own here, so that room stands for it.
 */
function rehypeSpots(spots: readonly TextSpot[]) {
  return (tree: Root) => {
    if (spots.length === 0) return;
    const last = new Map<string, Element>();
    const holds = new Map<string, Element>();
    const look = (node: Element, block: Element) => {
      if (node.tagName === SPOT_WORDS) {
        for (const key of String(node.properties["spots"]).split(" ")) {
          last.set(key, node);
          holds.set(key, block);
        }
      }
      for (const child of node.children) if (child.type === "element") look(child, block);
    };
    const blocks = tree.children.flatMap((block) => (block.type !== "element" ? [] : block.tagName === "ul" || block.tagName === "ol" ? block.children.filter((item) => item.type === "element") : [block]));
    for (const block of blocks) look(block, block);
    for (const [key, node] of last) node.properties["ends"] = [node.properties["ends"], key].filter(Boolean).join(" ");
    const room = new Map<Element, { spots: string[]; places: string[] }>();
    for (const { key, start } of spots) {
      const block = holds.get(key) ?? blocks.findLast(({ position }) => position && position.start.offset! <= start && start < position.end.offset!);
      if (!block) continue;
      const there = room.get(block) ?? { spots: [], places: [] };
      room.set(block, there);
      there.spots.push(key);
      if (!holds.has(key)) there.places.push(key);
    }
    const notes = (block: Element): Element[] => {
      const there = room.get(block);
      return there ? [{ type: "element", tagName: SPOT_NOTES, properties: { spots: there.spots.join(" "), places: there.places.join(" ") }, children: [] }] : [];
    };
    for (const block of blocks) if (block.tagName === "li") block.children.push(...notes(block));
    tree.children = tree.children.flatMap((block) => (block.type === "element" && block.tagName !== "li" ? [block, ...notes(block)] : [block]));
  };
}

interface Place {
  "data-from"?: number;
  "data-to"?: number;
}

const placeOf = (props: Place): Place => ({ "data-from": props["data-from"], "data-to": props["data-to"] });

// --- How each element is drawn ---------------------------------------------------------------

function components(headingLevel: number, drafting: boolean): Partial<Components> {
  const heading = (level: number) =>
    function Heading({ children, ...rest }: { children?: ReactNode; "data-person"?: string } & Place) {
      const Tag = `h${Math.min(6, level + headingLevel - 1)}` as "h2";
      return (
        <Tag data-level={level} data-person={rest["data-person"]} {...placeOf(rest)}>
          {children}
        </Tag>
      );
    };
  return {
    h1: heading(1),
    h2: heading(2),
    h3: heading(3),
    h4: heading(4),
    h5: heading(5),
    h6: heading(6),
    a: SafeLink,
    img: Picture,
    input: TaskBox,
    table: ({ children, ...rest }) => (
      <Wide label="Table" {...placeOf(rest as Place)}>
        <table>{children}</table>
      </Wide>
    ),
    // The empty corner of a table is not the heading of anything.
    // oxlint-disable-next-line jsx-a11y/control-has-associated-label
    th: ({ children, style }) => (children ? <th style={style}>{children}</th> : <td />),
    pre: ({ children, node, ...rest }) => {
      const named = namedBlock(node);
      if (named) {
        const { kind, source } = named;
        return <div {...placeOf(rest as Place)}>{kind === "copy" ? <WordsToSend text={source} drafting={drafting} /> : <DataFigure kind={kind} source={source} />}</div>;
      }
      return (
        <Wide label="Code" {...placeOf(rest as Place)}>
          <pre>{children}</pre>
        </Wide>
      );
    },
    ...({
      [CLAIM_WORDS]: ClaimWords,
      [CLAIM_MARKER]: ClaimMarker,
      [SAYS]: ClaimSays,
      [PERSON_WORDS]: PersonWords,
      [SPOT_WORDS]: SpotWords,
      [SPOT_NOTES]: SpotNotes,
    } as Partial<Components>),
  };
}

/** Fences that are no code: charts and tables that an agent writes as data, and words to send. */
function namedBlock(node: Element | undefined): { kind: "chart" | "table" | "copy"; source: string } | null {
  const code = node?.children[0];
  if (code?.type !== "element" || code.children[0]?.type !== "text") return null;
  const classes = code.properties["className"];
  const kind = (["chart", "table", "copy"] as const).find((each) => Array.isArray(classes) && classes.some((name) => name.toLowerCase() === `language-${each}`));
  return kind ? { kind, source: code.children[0].value } : null;
}

/** The parser escapes spaces and accents in addresses. A name that was never escaped stays as it is. */
function decoded(address: string): string {
  try {
    return decodeURI(address);
  } catch {
    return address;
  }
}

function Picture({ src, alt }: { src?: string | undefined; alt?: string | undefined }) {
  const address = use(Pictures);
  const stored = src !== undefined && !/^([a-z][a-z0-9+.-]*:|\/)/i.test(src);
  if (!address || !stored) return <span className={styles.image}>Picture: {alt || "no description"}</span>;
  return <img className={styles.picture} src={address(decoded(src))} alt={alt ?? ""} loading="lazy" />;
}

function SafeLink({ href = "", children }: { href?: string | undefined; children?: ReactNode }) {
  if (href.startsWith("#")) return <a href={href}>{children}</a>;
  if (!/^(https?|mailto):/i.test(href)) return <>{children}</>;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

function TaskBox({ checked }: { checked?: boolean | undefined }) {
  return (
    <span className={styles.box} data-done={checked || undefined}>
      <span className="visually-hidden">{checked ? "Done: " : "To do: "}</span>
    </span>
  );
}

function PersonWords({ children }: { children?: ReactNode }) {
  return <span className={styles.person}>{children}</span>;
}
