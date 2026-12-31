import { useState } from "react";
import type { Attention } from "@/api/contract";
import { Button, TextButton } from "@/components/Button";
import { clock } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { Needs, titleOf } from "@/views/desk/needs/Needs";
import styles from "./digest/Digest.module.css";
import { awayOn, isAwayLong, obstacleWords } from "./headline";
import { useItems } from "./items";
import { FinishButton } from "./limits/Verbs";
import { useProof } from "./proof";

/** Above the work of a job that has not ended: the one thing somebody has to decide, as it stands on the desk. */
export function JobNeeds() {
  const { job } = useProof();
  const items = [...useItems().filter(({ kind }) => kind !== "outage" && kind !== "away"), ...useAway()];
  // The one that somebody reads stays, whatever comes or goes before it.
  const [shown, setShown] = useState({ id: "", at: 0 });
  const place = items.findIndex(({ id }) => id === shown.id);
  const at = place >= 0 ? place : shown.at < items.length ? shown.at : 0;
  const id = items[at]?.id ?? "";
  if (id !== shown.id || at !== shown.at) setShown({ id, at });
  const next = items.length > 1 && items[(at + 1) % items.length];
  return (
    <>
      <Needs items={items.slice(at, at + 1)} jobs={[]} here aside={next && <span className={styles.count}>{`${at + 1} of ${items.length}`}</span>} after={next && <Next item={next} onNext={() => setShown({ id: "", at: at + 1 })} />} />
      {items.length === 0 && job.stall && <Stuck obstacle={job.stall.obstacle} />}
    </>
  );
}

/** By name, because nothing else on the page says what else there is. */
function Next({ item, onNext }: { item: Attention; onNext: () => void }) {
  return (
    <TextButton className={styles.next} onClick={onNext}>
      Or first: <bdi>{titleOf(item)}</bdi>
    </TextButton>
  );
}

/** The desk says what is away, and joins the jobs that wait for the same. The line under the title has said it here, so this asks. */
function useAway(): Attention[] {
  const { job, mayAct } = useProof();
  const now = useNow();
  const told = awayOn(useItems());
  const since = isAwayLong(job, now) ? job.away?.since : told?.since;
  if (since === undefined || !mayAct) return [];
  const isModel = job.away ? job.away.with === "model" : told?.kind === "outage";
  return [
    {
      id: `${job.id}:away`,
      kind: isModel ? "outage" : "away",
      job_id: job.id,
      job_title: job.title,
      text: isModel ? "Which model should go on with it?" : "Wait, or finish with what there is?",
      detail: `Dobby has been trying since ${clock(since)}, and goes on trying.`,
      may_answer: true,
      since,
      question: null,
      action: null,
      suggested_limit_usd: null,
    },
  ];
}

/** It goes round in a circle, and somebody may know another way. */
function Stuck({ obstacle }: { obstacle: string }) {
  const { mayAct, instruct } = useProof();
  if (!mayAct) return null;
  const title = "What else could Dobby try?";
  return (
    <section className={styles.block} aria-label={title}>
      <h2>{title}</h2>
      <p className={styles.look}>{`${obstacleWords(obstacle)} Dobby goes on by itself, in another way.`}</p>
      <div className={styles.start}>
        <Button look="ink" onClick={() => instruct({})}>
          Say what else to try
        </Button>
        <FinishButton />
      </div>
    </section>
  );
}
