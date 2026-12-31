import { useState } from "react";
import type { Check } from "@/api/contract";
import { useRerunCheck, useWaiveCheck } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import { useProof } from "../proof";
import styles from "./Why.module.css";

const AGAIN = new Set<Check["status"]>(["could_not_run", "stale"]);
/** Whether a person can take the work with what this check says of it. */
export const mayAccept = ({ status }: Pick<Check, "status">): boolean => status === "failed" || status === "could_not_run";
const WAIVABLE = new Set<Check["status"]>(["failed", "could_not_run", "stale", "not_run"]);

export interface CheckActsProps {
  check: Check;
  /** The checks that are open for the same reason. They are accepted together. */
  also?: readonly string[];
}

const alone: readonly string[] = [];

/** What a person can do about a check that has not passed. */
export function CheckActs({ check, also = alone }: CheckActsProps) {
  const { job, mayAct } = useProof();
  const [waiving, setWaiving] = useState(false);
  const rerun = useRerunCheck(job.id);
  const bad = mayAccept(check);
  if (!mayAct || (!bad && !AGAIN.has(check.status))) return null;
  return (
    <div className={styles.acts}>
      {AGAIN.has(check.status) && (
        <TextButton aria-disabled={rerun.isPending || undefined} onClick={() => !rerun.isPending && rerun.mutate(check.id)}>
          Check it again
        </TextButton>
      )}
      {bad && !waiving && <TextButton onClick={() => setWaiving(true)}>Accept it as it is</TextButton>}
      {rerun.error && <Problem error={rerun.error} />}
      {waiving && WAIVABLE.has(check.status) && <Waive check={check} also={also} onClose={() => setWaiving(false)} />}
    </div>
  );
}

/** Accepting a gap takes a reason, because the result is delivered with it. */
export function Waive({ check, also, onClose }: Required<CheckActsProps> & { onClose: () => void }) {
  const { job } = useProof();
  const [reason, setReason] = useState("");
  const waive = useWaiveCheck(job.id);
  const enough = reason.trim().length >= 3;
  return (
    <form
      className={styles.waive}
      onSubmit={(event) => {
        event.preventDefault();
        if (enough) waive.mutate({ checkId: check.id, reason: reason.trim(), also: [...also] }, { onSuccess: onClose });
      }}
    >
      <TextField
        label="Why is this acceptable?"
        hint="It is shown with the result, and lasts until the work changes."
        value={reason}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here
        autoFocus
        onChange={(event) => setReason(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Escape") return;
          event.stopPropagation();
          onClose();
        }}
      />
      <div className={styles.acts}>
        <Button type="submit" size="lesser" disabled={!enough} busy={waive.isPending}>
          Accept this gap
        </Button>
        <Button size="lesser" onClick={onClose}>
          Leave it open
        </Button>
      </div>
      {waive.error && <Problem error={waive.error} />}
    </form>
  );
}
