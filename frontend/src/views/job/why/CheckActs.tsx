import type { Check } from "@/api/contract";
import { useRerunCheck, useWaiveCheck } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { useProof } from "../proof";
import styles from "./Why.module.css";

const AGAIN = new Set<Check["status"]>(["could_not_run", "stale"]);
const ACCEPTED = new Set<Check["status"]>(["failed", "could_not_run"]);

/** What a person can do about a check that has not passed. */
export function CheckActs({ check }: { check: Check }) {
  const { job, mayAct } = useProof();
  const rerun = useRerunCheck(job.id);
  const leave = useWaiveCheck(job.id);
  const again = AGAIN.has(check.status);
  const accepted = ACCEPTED.has(check.status);
  if (!mayAct || (!again && !accepted)) return null;
  const error = rerun.error ?? leave.error;
  return (
    <div className={styles.acts}>
      {again && (
        <TextButton aria-disabled={rerun.isPending || undefined} onClick={() => !rerun.isPending && rerun.mutate(check.id)}>
          Check it again
        </TextButton>
      )}
      {accepted && (
        <TextButton aria-disabled={leave.isPending || undefined} onClick={() => !leave.isPending && leave.mutate({ checkId: check.id, reason: LEFT, also: [] })}>
          Leave it
        </TextButton>
      )}
      {error && <Problem error={error} />}
    </div>
  );
}

/** The reason that is recorded when somebody takes a result with what a check found in it. */
export const LEFT = "Left as it is";
