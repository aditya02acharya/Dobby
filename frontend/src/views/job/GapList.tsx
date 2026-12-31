import type { Gap } from "@/api/contract";
import { TextButton } from "@/components/Button";
import styles from "./Outcome.module.css";
import { useProof } from "./proof";
import { CheckActs } from "./why/CheckActs";

/** "Closes when the check has run." Some records start with these words already. */
export function closesWhen(resolution: string): string {
  const words = resolution.trim();
  if (!words) return "";
  const whole = /^closes when\b/i.test(words) ? words : `Closes when ${words.replace(/^[A-Z](?=[a-z])/, (first) => first.toLowerCase())}`;
  return /[.!?…]$/.test(whole) ? whole : `${whole}.`;
}

export interface GapListProps {
  gaps: readonly Gap[];
  /** False where one button does it for all of them. */
  acts?: boolean;
  onGo?: () => void;
}

/** What keeps a job from being complete, what would close each gap, and what a person can do about it there. */
export function GapList({ gaps, acts = true, onGo }: GapListProps) {
  const { job, ended, go, open } = useProof();
  return (
    <ul className={styles.gaps}>
      {gaps.map((gap) => {
        const line = job.brief.clauses.find((clause) => clause.id === gap.clause_id);
        const check = job.checks.find((each) => each.id === gap.check_id);
        return (
          <li key={`${gap.check_id} ${gap.text}`}>
            <p>{gap.text}</p>
            <p className="quiet">
              {closesWhen(gap.resolution)}{" "}
              {line && (
                <TextButton
                  onClick={() => {
                    go({ clause: line.id, check: gap.check_id ?? undefined, claim: undefined });
                    open("brief");
                    onGo?.();
                  }}
                >
                  Line {line.number}
                </TextButton>
              )}
              {!line && check && check.proofs.length > 0 && (
                <TextButton
                  onClick={() => {
                    go({ why: undefined, clause: undefined, check: check.id, claim: undefined });
                    open("evidence");
                    onGo?.();
                  }}
                >
                  Why
                </TextButton>
              )}
            </p>
            {/* While it works, Dobby sees to it. */}
            {acts && ended && check && <CheckActs check={check} also={gap.also} />}
          </li>
        );
      })}
    </ul>
  );
}
