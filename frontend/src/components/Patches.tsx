import type { ReactNode } from "react";
import type { Check, CheckStatus } from "@/api/contract";
import { checkWord, tally, tallyWords } from "@/lib/checks";
import styles from "./Patches.module.css";

/** One check. Say its status in words beside it: the patch itself is hidden from screen readers. */
export function Patch({ status }: { status: CheckStatus }) {
  return <i className={styles.patch} data-status={status} aria-hidden="true" />;
}

/** A patch with its status in words for those who cannot see it, for lists of checks. */
export function PatchFor({ status }: { status: CheckStatus }) {
  return (
    <span className={styles.lone}>
      <Patch status={status} />
      <span className="visually-hidden">{`${checkWord(status)}: `}</span>
    </span>
  );
}

export interface PatchStripProps {
  /** In clause order. */
  checks: readonly Pick<Check, "status">[];
  /** Replaces "1 failed, 6 passed, 3 not yet run". There is always a sentence beside the patches. */
  children?: ReactNode;
  /** Nothing more will be run. */
  ended?: boolean;
}

/** More than this many are drawn narrower, so that a long brief still makes one strip. */
const MANY = 12;

export function PatchStrip({ checks, children, ended }: PatchStripProps) {
  return (
    <span className={styles.strip}>
      {checks.length > 0 && (
        <span className={styles.patches} data-many={checks.length > MANY || undefined}>
          {checks.map((check, index) => (
            // oxlint-disable-next-line react/no-array-index-key -- a patch is only its place and status
            <Patch key={index} status={check.status} />
          ))}
        </span>
      )}
      <span className={styles.words}>{children ?? tallyWords(tally(checks), ended)}</span>
    </span>
  );
}

export interface RequirementStripProps {
  met: number;
  total: number;
  failedChecks: number;
}

/** For a job of which only the totals are known: one patch for each requirement met or still open. */
export function RequirementStrip({ met, total, failedChecks }: RequirementStripProps) {
  if (total === 0) return <span className={styles.words}>No requirements agreed yet</span>;
  const patches = Array.from({ length: total }, (_, index) => ({
    status: index < met ? ("passed" as const) : ("not_run" as const),
  }));
  return (
    <span className={styles.strip}>
      <PatchStrip checks={patches}>{`${met} of ${total} requirements met`}</PatchStrip>
      {failedChecks > 0 && (
        <PatchStrip checks={[{ status: "failed" }]}>{failedChecks === 1 ? "1 check failed" : `${failedChecks} checks failed`}</PatchStrip>
      )}
    </span>
  );
}
