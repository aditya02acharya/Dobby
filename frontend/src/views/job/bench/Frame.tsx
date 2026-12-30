import type { ReactNode } from "react";
import type { Claim } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { useIsNarrow, useIsPhone } from "@/lib/useMediaQuery";
import { useProof } from "../proof";
import type { SpeakingProps } from "../why/Speaking";
import { Speaking, spokenCount } from "../why/Speaking";
import { chosenIn, Why } from "../why/Why";
import styles from "./Bench.module.css";

export interface FrameProps {
  shape: string;
  bar: ReactNode;
  spoken: SpeakingProps;
  /** Statements that say beside their own words what is wrong with them, when there is no margin. */
  inText?: (claim: Claim) => boolean;
  /** Something about the work that stands beside it, such as what a page asks. */
  beside?: ReactNode;
  children: ReactNode;
}

/** The work in the middle and why it is so at the right. Where there is no room for both, *Why* opens when something is selected. */
export function Frame({ shape, bar, spoken, inText, beside, children }: FrameProps) {
  const { job, search, go } = useProof();
  const isNarrow = useIsNarrow();
  const isPhone = useIsPhone();
  const shown = !isNarrow || isPhone || search.panel === "evidence" || chosenIn(job, search) !== null;
  const inColumn = isNarrow && !isPhone;
  const rest = { ...spoken, claims: spoken.claims.filter((claim) => !inText?.(claim)) };
  return (
    <div className={styles.bench} data-shape={shape} data-why={shown || undefined}>
      <div className={styles.scroll}>
        <div className={styles.column}>
          <div className={styles.bar}>
            {bar}
            {!shown && (
              <TextButton className="small" onClick={() => go({ panel: "evidence" })}>
                Why
              </TextButton>
            )}
          </div>
          <div className={styles.work}>
            {children}
            {isNarrow && spokenCount(rest) > 0 && (
              <section className={styles.below} aria-label="To look at">
                <Speaking {...rest} />
              </section>
            )}
            {isNarrow && beside}
          </div>
        </div>
      </div>
      {shown && (
        <Why
          // Beside the column that already says it, nothing is said a second time.
          spoken={inColumn ? { claims: [], conflicts: [], checks: [] } : spoken}
          {...(inColumn && { saidBeside: (claim: Claim) => spoken.claims.some(({ id }) => id === claim.id) })}
          narrow={isNarrow}
          beside={isNarrow ? null : beside}
        />
      )}
    </div>
  );
}
