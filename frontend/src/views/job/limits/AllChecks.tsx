import type { Check, CheckStatus } from "@/api/contract";
import { useModels } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { PatchFor } from "@/components/Patches";
import { judgedWords } from "@/lib/judges";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

const groups: readonly { title: string; statuses: readonly CheckStatus[] }[] = [
  { title: "Not met", statuses: ["failed"] },
  { title: "Could not be checked", statuses: ["could_not_run"] },
  { title: "Not checked yet", statuses: ["running", "stale", "not_run"] },
  { title: "Accepted", statuses: ["waived"] },
];

/** Every check of the job, with who judged it. What anybody has to do about one stands where it can be done. */
export function AllChecks({ onGo }: { onGo?: () => void }) {
  const { job } = useProof();
  const models = useModels().data;
  const { checks, outcome } = job;
  const passed = checks.filter(({ status }) => status === "passed");
  const shown = outcome?.shown ?? [];
  if (checks.length + shown.length === 0) return null;
  return (
    <section className={styles.checks} aria-label="Every check">
      <h3>Every check</h3>
      {groups.map(({ title, statuses }) => {
        const those = checks.filter(({ status }) => statuses.includes(status));
        return (
          those.length > 0 && (
            <div key={title}>
              <h4>{`${title}: ${those.length}`}</h4>
              <Names checks={those} onGo={onGo} />
            </div>
          )
        );
      })}
      {passed.length > 0 && (
        <details>
          <summary>{judgedWords(passed, models)}</summary>
          <Names checks={passed} onGo={onGo} />
        </details>
      )}
      {shown.length > 0 && (
        <div>
          <h4>Shown</h4>
          <ul>
            {shown.map((each) => (
              <li key={each}>{each}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Names({ checks, onGo }: { checks: readonly Check[]; onGo: (() => void) | undefined }) {
  const { go, open } = useProof();
  return (
    <ul>
      {checks.map((check) => (
        <li key={check.id} className={styles.check}>
          <PatchFor status={check.status} />
          <span>
            <TextButton
              onClick={() => {
                go({ clause: check.clause_id ?? undefined, check: check.id, claim: undefined });
                open("evidence");
                onGo?.();
              }}
            >
              {check.name}
            </TextButton>
            {check.status === "waived" && <span className="quiet">{` by ${check.waived_by ?? "a person"}`}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
