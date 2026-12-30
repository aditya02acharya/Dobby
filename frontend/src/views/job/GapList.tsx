import type { Gap } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { useProof } from "./proof";
import styles from "./Outcome.module.css";

/** "Closes when the check has run." Some records start with these words already. */
export function closesWhen(resolution: string): string {
  const words = resolution.trim();
  if (!words) return "";
  const whole = /^closes when\b/i.test(words) ? words : `Closes when ${words.replace(/^[A-Z](?=[a-z])/, (first) => first.toLowerCase())}`;
  return /[.!?…]$/.test(whole) ? whole : `${whole}.`;
}

/** What keeps a job from being complete, and what would close each gap. */
export function GapList({ gaps, onGo }: { gaps: readonly Gap[]; onGo?: () => void }) {
  const { job, go, open } = useProof();
  return (
    <ul className={styles.gaps}>
      {gaps.map((gap) => {
        const line = job.brief.clauses.find((clause) => clause.id === gap.clause_id);
        return (
          <li key={`${gap.check_id} ${gap.text}`}>
            <p>{gap.text}</p>
            <p className="quiet">
              {closesWhen(gap.resolution)}{" "}
              {line && (
                <TextButton
                  onClick={() => {
                    go({ clause: line.id });
                    open("brief");
                    onGo?.();
                  }}
                >
                  Line {line.number}
                </TextButton>
              )}
            </p>
          </li>
        );
      })}
    </ul>
  );
}
