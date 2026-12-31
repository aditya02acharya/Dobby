import type { Check, Claim, Clause, Deliverable, DeliverableContent, JobDetail } from "@/api/contract";
import type { TextRange } from "./findWords";
import { searchable } from "./findWords";
import { MARKER } from "./manuscript/marks";

// Which part of a text answers which line of the brief. Nothing in the contract says so directly,
// so it is read from the records of the checks: a reviewer has to quote the place that shows
// whether a requirement is met, and a check of the evidence names the claims it is about.

export interface ClausePlace extends TextRange {
  clause: Clause;
}

export interface Answers {
  /** In the order of the text. */
  places: readonly ClausePlace[];
  /** Numbers of the claims that bear on each clause, by its id. */
  claims: ReadonlyMap<string, ReadonlySet<number>>;
}


export function answersIn(content: DeliverableContent | undefined, job: Pick<JobDetail, "brief" | "checks">): Answers {
  const text = content?.text ?? null;
  if (!content || text === null) return { places: [], claims: new Map() };
  const find = searchable(text);
  const places: ClausePlace[] = [];
  const claims = new Map<string, ReadonlySet<number>>();
  for (const clause of job.brief.clauses) {
    const checks = job.checks.filter((check) => check.clause_id === clause.id && isAbout(check, content.deliverable_id));
    const own = checks.flatMap((check) => check.proofs)
      .filter((proof) => proof.kind === "text" && isAbout(proof, content.deliverable_id))
      .flatMap((proof) => find(proof.content) ?? []);
    const distinct = own.filter((place, index) => own.findIndex((other) => other.from === place.from) === index);
    places.push(...distinct.map((place) => ({ ...place, clause })));
    const numbers = new Set(checks.flatMap(claimsNamed));
    for (const mark of content.marks) {
      if (distinct.some((place) => mark.start < place.to && place.from < mark.marker_end)) numbers.add(mark.claim_number);
    }
    if (numbers.size > 0) claims.set(clause.id, numbers);
  }
  return { places: places.toSorted((a, b) => a.from - b.from), claims };
}

function isAbout(record: { deliverable_id: string | null }, deliverable: string): boolean {
  return record.deliverable_id === null || record.deliverable_id === deliverable;
}

function claimsNamed(check: Check): number[] {
  const words = [check.summary, ...check.proofs.map((proof) => proof.content)].join("\n");
  return Array.from(words.matchAll(MARKER), (match) => Number(match[1]));
}

/** The claims of one file: those its text cites, in the order of the text, then those only recorded for it. */
export function claimsOf(
  deliverable: Pick<Deliverable, "id">,
  content: DeliverableContent | undefined,
  claims: readonly Claim[],
): Claim[] {
  const byNumber = new Map(claims.map((claim) => [claim.number, claim]));
  const marks = (content?.marks ?? []).toSorted((a, b) => a.start - b.start || a.marker_end - b.marker_end);
  const cited = [...new Set(marks.map((mark) => mark.claim_number))].flatMap((number) => byNumber.get(number) ?? []);
  const seen = new Set(cited);
  return [...cited, ...claims.filter((claim) => !seen.has(claim) && claim.deliverable_ids.includes(deliverable.id))];
}
