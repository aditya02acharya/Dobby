import { useState } from "react";
import type { Check } from "@/api/contract";
import { useRerunCheck, useWaiveCheck } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { PatchFor } from "@/components/Patches";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

const AGAIN = new Set<Check["status"]>(["could_not_run", "stale"]);
const WAIVABLE = new Set<Check["status"]>(["failed", "could_not_run", "stale", "not_run"]);

/** One check, with what it found. Its proof opens in the margin beside the work. */
export function CheckLine({ check }: { check: Check }) {
  const { job, search, go, mayAct, open } = useProof();
  const [waiving, setWaiving] = useState(false);
  const rerun = useRerunCheck(job.id);
  const showing = search.check === check.id;
  const bad = check.status === "failed" || check.status === "could_not_run";

  const show = () => {
    go({
      check: showing ? undefined : check.id,
      claim: undefined,
      ...(check.deliverable_id && !showing && { deliverable: check.deliverable_id, version: undefined, compare: undefined }),
    });
    if (!showing) open("evidence");
  };

  return (
    <li className={styles.check} data-status={check.status}>
      <PatchFor status={check.status} />
      <div>
        <p className={styles.name}>{check.name}</p>
        {check.summary && <p>{check.summary}</p>}
        {check.status === "waived" && check.waived_reason && (
          <p className="ink">{`Accepted by ${check.waived_by ?? "a person"}: ${check.waived_reason}`}</p>
        )}
        {bad && check.attempts > 1 && <p className="quiet">{`After ${count(check.attempts, "attempt")}`}</p>}
        <p className={styles.verbs}>
          {check.proofs.length > 0 && (
            <TextButton aria-expanded={showing} onClick={show}>
              {showing ? "Hide the proof" : "Show the proof"}
            </TextButton>
          )}
          {mayAct && AGAIN.has(check.status) && (
            <TextButton disabled={rerun.isPending} onClick={() => rerun.mutate(check.id)}>
              Check it again
            </TextButton>
          )}
          {mayAct && bad && !waiving && <TextButton onClick={() => setWaiving(true)}>Accept as it is</TextButton>}
        </p>
        {rerun.error && <Problem error={rerun.error} />}
        {waiving && WAIVABLE.has(check.status) && <Waive check={check} onClose={() => setWaiving(false)} />}
      </div>
    </li>
  );
}

/** Accepting a gap takes a reason, because the result is delivered with it. */
function Waive({ check, onClose }: { check: Check; onClose: () => void }) {
  const { job } = useProof();
  const [reason, setReason] = useState("");
  const waive = useWaiveCheck(job.id);
  const enough = reason.trim().length >= 3;
  return (
    <form
      className={styles.edit}
      onSubmit={(event) => {
        event.preventDefault();
        if (enough) waive.mutate({ checkId: check.id, reason: reason.trim() }, { onSuccess: onClose });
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
      <div className={styles.buttons}>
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
