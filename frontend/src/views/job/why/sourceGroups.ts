import type { Claim, Evidence, JobDetail, Source } from "@/api/contract";
import { claimStanding } from "@/lib/evidence";
import { withInputs } from "./standsOn";

export interface Used {
  source: Source;
  /** How many statements rest on it, and how many of them it does not show in full, nor any other source. */
  statements: number;
  short: number;
}

export interface SourceGroups {
  used: Used[];
  others: Source[];
}

/** What it does not show, or not in full. One that nobody has judged yet is not told of. */
const fallsShort = ({ located, support }: Evidence) => located === "not_found" || !["supported", "not_judged", "error"].includes(support);

/** Which sources hold the statements of the work, also through others that stand in no file. */
export function groupsOf({ sources, claims }: Pick<JobDetail, "sources" | "claims">): SourceGroups {
  const resting = withInputs(claims, claims.filter(({ deliverable_ids: files }) => files.length > 0));
  const all = sources.map((source): Used => {
    const passages = ({ evidence }: Claim) => evidence.filter(({ source_id: id }) => id === source.id);
    const on = resting.filter((claim) => passages(claim).length > 0);
    return { source, statements: on.length, short: on.filter((claim) => claimStanding(claim) !== "sound" && passages(claim).every(fallsShort)).length };
  });
  return {
    used: all.filter(({ statements }) => statements > 0).toSorted((one, other) => other.short - one.short || other.statements - one.statements),
    others: all.filter(({ statements }) => statements === 0).map(({ source }) => source).toReversed(),
  };
}
