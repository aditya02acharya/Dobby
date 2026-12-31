import type { Check, Gap, JobDetail } from "@/api/contract";

export interface SortedGaps {
  /** Something was found missing or wrong. */
  found: Gap[];
  /** Nothing was found wrong there. It only has to be looked at, for the first time or again. */
  unmade: Gap[];
  /** Checks that had no file to look at, because it was not written. They follow from that one gap. */
  idle: Gap[];
}

const UNMADE: ReadonlySet<Check["status"]> = new Set(["stale", "not_run"]);

/** Many gaps can have one cause, and then they are one thing to say. */
export function sortGaps({ outcome, checks, deliverables }: Pick<JobDetail, "outcome" | "checks" | "deliverables">): SortedGaps {
  const unwritten = new Set(deliverables.filter((each) => each.current_version === 0).map((each) => each.id));
  const nothingWritten = unwritten.size > 0 && unwritten.size === deliverables.length;
  const sorted: SortedGaps = { found: [], unmade: [], idle: [] };
  for (const gap of outcome?.gaps ?? []) {
    const check = checks.find(({ id }) => id === gap.check_id);
    const status = check?.status;
    if (status && UNMADE.has(status)) sorted.unmade.push(gap);
    else if (status === "could_not_run" && (nothingWritten || (check?.deliverable_id && unwritten.has(check.deliverable_id)))) sorted.idle.push(gap);
    else sorted.found.push(gap);
  }
  return sorted;
}

/** The verbs of `Gap.to_do`, which are buttons where a person can press them. */
export type Verb = "tell" | "accept" | "again";

const VERBS = /(?<tell>\btell Dobby\b)|(?<accept>\baccept (?:it|them|this|that|the new one|the \w+|Dobby[’']s look)\b)|(?<again>\bcheck it again\b|\bmake the checks\b)/gi;

/** "Tell Dobby to correct it, or accept it." in pieces, with what each of its verbs does. */
export function partsOf(sentence: string): { words: string; verb?: Verb }[] {
  const parts: { words: string; verb?: Verb }[] = [];
  let from = 0;
  for (const match of sentence.matchAll(VERBS)) {
    if (match.index > from) parts.push({ words: sentence.slice(from, match.index) });
    const verb = (["tell", "accept", "again"] as const).find((each) => match.groups?.[each]);
    parts.push({ words: match[0], ...(verb && { verb }) });
    from = match.index + match[0].length;
  }
  if (from < sentence.length) parts.push({ words: sentence.slice(from) });
  return parts;
}

/** What Dobby would be told: "Correct the total." out of "Tell Dobby to correct the total, or accept it." */
export function toldWords(sentence: string): string {
  const told = /\btell Dobby to (?<what>.+?)(?:, or | or accept\b|\.(?:\s|$)|$)/i.exec(sentence)?.groups?.["what"];
  return told ? `${told[0]!.toUpperCase()}${told.slice(1)}.` : "";
}

/** The headline of a partial result begins with its heaviest gap. The server ends both sentences alike. */
export const opensWith = (headline: string, { text }: Pick<Gap, "text">): boolean =>
  text !== "" && headline.startsWith(text.replace(/\.([”’]*)$/, "$1"));

/** "Closes when the check has run." Some records start with these words already. */
export function closesWhen(resolution: string): string {
  const words = resolution.trim();
  if (!words) return "";
  const whole = /^closes when\b/i.test(words) ? words : `Closes when ${words.replace(/^[A-Z](?=[a-z])/, (first) => first.toLowerCase())}`;
  return /[.!?…]$/.test(whole) ? whole : `${whole}.`;
}
