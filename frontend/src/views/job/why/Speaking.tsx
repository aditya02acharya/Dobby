import type { Check, Claim, Conflict, JobDetail } from "@/api/contract";
import { PatchFor } from "@/components/Patches";
import { speaks, tellingPassage } from "@/lib/speaks";
import { useProof } from "../proof";
import { ConflictTable } from "./Conflicts";
import styles from "./Why.module.css";

export interface Spoken {
  claims: Claim[];
  conflicts: Conflict[];
  checks: Check[];
}

/** What somebody has to know before relying on one file. What is as it should be is not in it. */
export function spokenOf(job: Pick<JobDetail, "conflicts" | "checks" | "outcome">, claims: readonly Claim[], deliverable?: string): Spoken {
  return {
    claims: claims.filter((claim) => speaks(claim) !== ""),
    conflicts: job.conflicts.filter(({ resolved }) => !resolved),
    // At the end each of them is a gap, and the outcome names it.
    checks: job.outcome ? [] : job.checks.filter((check) => check.deliverable_id === deliverable && check.status === "failed"),
  };
}

export const spokenCount = ({ claims, conflicts, checks }: Spoken): number => claims.length + conflicts.length + checks.length;

export interface SpeakingProps extends Spoken {
  /** False beside a text, where the number leads to the words. */
  spelled?: boolean;
  /** Where a statement is, when its words cannot be underlined there: "Slide 2". */
  placeOf?: ((claim: number) => string | undefined) | undefined;
}

export function Speaking({ claims, conflicts, checks, spelled = false, placeOf }: SpeakingProps) {
  const { job, search, go, open } = useProof();
  const title = (claim: Claim) =>
    (!spelled && job.sources.find((source) => source.id === tellingPassage(claim)?.source_id)?.title) || claim.text;
  return (
    <ul className={styles.speaking}>
      {checks.map((check) => (
        <li key={check.id}>
          <button
            type="button"
            aria-pressed={search.check === check.id}
            onClick={() => {
              go({ check: check.id, claim: undefined });
              open("evidence");
            }}
          >
            <PatchFor status={check.status} />
            <span>
              <b>{check.name}</b>
              <span>{check.summary}</span>
            </span>
          </button>
        </li>
      ))}
      {claims.map((claim) => (
        <li key={claim.id}>
          <button
            type="button"
            aria-pressed={search.claim === claim.number}
            onClick={() => {
              go({ claim: claim.number, check: undefined });
              open("evidence");
            }}
          >
            <span className={styles.number}>
              <span className="visually-hidden">Statement </span>
              {claim.number}
            </span>
            <span>
              <b>{title(claim)}</b>
              <span>
                {placeOf?.(claim.number) && `${placeOf(claim.number)}. `}
                {speaks(claim)}
              </span>
            </span>
          </button>
        </li>
      ))}
      {conflicts.map((conflict) => (
        <li key={conflict.id}>
          <details className={styles.disagree}>
            <summary>
              <b>Sources disagree</b>
              <span>{conflict.summary}</span>
            </summary>
            <ConflictTable conflict={conflict} />
          </details>
        </li>
      ))}
    </ul>
  );
}
