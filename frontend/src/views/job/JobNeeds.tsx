import { useState } from "react";
import { useDesk } from "@/api/desk";
import { TextButton } from "@/components/Button";
import { durationInFull } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { Needs } from "@/views/desk/needs/Needs";
import styles from "./digest/Digest.module.css";
import { FinishButton } from "./limits/Verbs";
import { useProof } from "./proof";

/** Above the work of a job that has not ended: the one thing somebody has to decide, as it stands on the desk. */
export function JobNeeds() {
  const { job } = useProof();
  const [passed, setPassed] = useState(0);
  const items = (useDesk().data?.attention ?? []).filter((item) => item.job_id === job.id);
  const at = passed % Math.max(1, items.length);
  const count = items.length > 1 && (
    <span className={styles.count}>
      {`${at + 1} of ${items.length}`}
      <TextButton onClick={() => setPassed(at + 1)}>Next</TextButton>
    </span>
  );
  return (
    <>
      <Needs items={items.slice(at, at + 1)} jobs={[]} here aside={count} />
      {items.length === 0 && job.stall && <Stalled />}
    </>
  );
}

function Stalled() {
  const { stall } = useProof().job;
  const now = useNow();
  if (!stall) return null;
  const title = `Nothing new for ${durationInFull(Math.max(1, Math.round((now - Date.parse(stall.since)) / 60_000)))}`;
  return (
    <section className={styles.block} aria-label={title}>
      <h2>{title}</h2>
      <p className={styles.look}>
        {stall.obstacle} {stall.response}
      </p>
      <div className={styles.start}>
        <FinishButton />
      </div>
    </section>
  );
}
