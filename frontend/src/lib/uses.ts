import type { FileInfo, MaterialUse } from "@/api/contract";
import type { PasteKind } from "./paste";

// What something handed over is for, guessed from its type and the person's words. When in doubt it
// is there for its facts: a fact that is quoted by mistake can be seen, one that is hidden cannot.
// The rules read English, and what German asks of code. The model reads the request once more, in
// any language.

export interface Handed {
  file: Pick<FileInfo, "name" | "has_look">;
  /** Set for a paste. */
  what?: PasteKind | undefined;
  /** A folder with a program in it, packed as one file. */
  project?: boolean | undefined;
}

const CODE = /\.(?:py|ipynb|[cm]?[jt]sx?|java|kt|go|rs|c|cc|cpp|h|hpp|cs|rb|php|swift|scala|sh|sql|r|lua|pl|html?|css|vue|svelte)$/i;
/** Kinds that Dobby reads and cannot write again as they were. */
const FIXED = /\.(?:pdf|png|jpe?g|gif|webp|heic|tiff?|mp3|wav|m4a|ogg|mp4|eml|msg|mbox|sqlite3?|db|zip)$/i;
const TEMPLATE = /\.(?:pot|dot)[xm]$/i;

const CHANGES = /\b(?:fix|repair|debug|correct(?!\s*\?)|refactor|rewrite|extend|update|refresh|change|edit|translate|shorten|simplify|clean up|roll(?: it)? forward|speed up|(?:fail|crash|break)(?:s|ing)?|(?:does|is)(?: not|n[’']t) work\w*)\b|(?<!\p{L})(?:reparier|beheb|korrigier|verbesser|(?:ver)?änder(?!ung)|erweiter|ergänz|übersetz|funktioniert nicht|stürzt|bricht)/iu;
const EXPLAINS = /\b(?:explain|compare|summari[sz]e|describe|understand|review|what (?:does|is)|how does)\b|(?<!\p{L})(?:erkläre?|erklären|vergleichen?|fasse?|zusammenfassen|beschreiben?|beschreib|verstehen|prüfen?|was (?:macht|tut|ist))(?!\p{L})/iu;
/** A question in any language wants an answer, and no file back. */
const ASKS = /[?？؟][\s"”»)]*$/;
const LOOKS = /\b(?:look and feel|house style|corporate design|brand(?:ing)?|template|in (?:our|the|this|its|the same|a similar) (?:\w+ )?(?:look|style|design|format|layout)|(?:look|looks|styled?|designed) like)\b/i;
const BACKGROUND = /\b(?:as|for|just|only) (?:background|context)\b/i;
/** "Use brand.pptx as the template": the example is named before the words, and otherwise after them. */
const AS_THE = /\bas (?:an? |the |our )?$/i;
/** Where the words about the look end: "in our look, from the trial report". */
const FROM = /\b(?:from|with|using|about)\b/i;
/** "update this deck", but not "a report on how fares change". */
const CHANGES_IT = /\b(?:fix|correct|update|refresh|change|edit|translate|shorten|simplify|roll forward)\b(?: \w+){0,3} (?:(decks?|slides|presentations?)|documents?|docs?|report|paper|letter|contract)\b/i;
/** "translate this", which says what it means only where there is one thing. */
const CHANGES_THIS = /\b(?:fix|correct|update|refresh|change|edit|translate|shorten|simplify) (?:it|this)\b/i;

const isDeck = ({ file }: Handed): boolean => /\.(?:pp[ts]|pot)[xm]$/i.test(file.name);

/** Whether the words ask to change this one. `beside` is everything that is handed over, this one too. */
function asksToChange(handed: Handed, words: string, beside: readonly Handed[]): boolean {
  if (beside.length === 1) return CHANGES_IT.test(words) || CHANGES_THIS.test(words);
  const asked = CHANGES_IT.exec(words);
  const wantsDeck = Boolean(asked?.[1]);
  if (!asked || isDeck(handed) !== wantsDeck) return false;
  return beside.filter((each) => each.file.has_look && isDeck(each) === wantsDeck).length === 1 || mentions(asked[0], handed.file.name);
}

/** Whether the words ask for the look of this one. Another document beside the example is there for what it says. */
function asksForLook(handed: Handed, words: string, beside: readonly Handed[]): boolean {
  if (TEMPLATE.test(handed.file.name)) return true;
  if (!LOOKS.test(words)) return false;
  const canHaveOne = beside.filter(({ file }) => file.has_look);
  if (canHaveOne.length === 1) return true;
  return words.split("\n").some((line) => {
    const found = LOOKS.exec(line);
    if (!found) return false;
    const before = line.slice(0, found.index);
    const said = AS_THE.test(before) ? before.split(FROM).at(-1)! : line.slice(found.index).split(FROM)[0]!;
    return mentions(said, handed.file.name);
  });
}

export const isCode = ({ file, what, project }: Handed): boolean => Boolean(project) || what === "code" || (what === undefined && CODE.test(file.name));

/** What the words ask of a deck or document that has a look of its own. Both is a question worth asking. */
export function pointsBothWays(handed: Handed, words: string, beside: readonly Handed[]): boolean {
  return handed.file.has_look && asksForLook(handed, words, beside) && asksToChange(handed, words, beside);
}

/** Null where nothing speaks for more than facts. */
export function guessUse(handed: Handed, words: string, beside: readonly Handed[]): MaterialUse | null {
  if (isCode(handed)) return (EXPLAINS.test(words) || ASKS.test(words)) && !CHANGES.test(words) ? null : "change";
  if (handed.file.has_look) {
    if (asksForLook(handed, words, beside)) return "look";
    if (asksToChange(handed, words, beside)) return "change";
  }
  const line = words.split("\n").find((each) => BACKGROUND.test(each));
  return line !== undefined && (beside.length === 1 || mentions(line, handed.file.name)) ? "background" : null;
}

/** Whether a line speaks of a file, by a word of its name: "Use the handbook as background". */
function mentions(line: string, name: string): boolean {
  const own = name.replace(/\.[^.]+$/, "").toLowerCase().split(/[^\p{L}\d]+/u).filter((word) => word.length > 3);
  const said = line.toLowerCase();
  return own.some((word) => said.includes(word));
}

/** The uses that suit a type, the likeliest first, and then the others. */
export function usesFor(handed: Handed): { suits: MaterialUse[]; others: MaterialUse[] } {
  const suits: MaterialUse[] = isCode(handed) ? ["change", "facts"] : handed.file.has_look ? ["look", "change", "facts"] : ["facts", "background", "follow"];
  const others = (["facts", "background", "follow", "change"] as const).filter((use) => !suits.includes(use) && (use !== "change" || !FIXED.test(handed.file.name)));
  return { suits, others };
}

/** What choosing it does, in one line. */
export const effectWords: Record<MaterialUse, string> = {
  facts: "Its statements may be quoted.",
  change: "You get this back with the changes you ask for.",
  look: "The result is built on it. Its words and figures stay out.",
  follow: "The result is checked against its rules.",
  background: "Dobby reads it. Nothing in the result may rest on it.",
};

/** Whether something may be quoted when nobody says otherwise. */
export const isQuoted = (use: MaterialUse): boolean => use !== "look" && use !== "background";
