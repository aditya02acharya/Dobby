import type { ReactNode } from "react";
import type { Gap } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useRerunCheck } from "@/api/jobs";
import { Button } from "@/components/Button";
import { Hatching } from "@/components/Gauge";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import { count } from "@/lib/time";
import { numberWord } from "@/lib/words";
import { GapList } from "./GapList";
import { sortGaps } from "./gaps";
import styles from "./Outcome.module.css";
import { FinishButton } from "./limits/Verbs";
import { useProof } from "./proof";

/** Above the sheet: how a finished job came out, or what holds up one that is not finished. */
export function OutcomeOrNotice() {
  const { job, ended } = useProof();
  if (ended) return <Outcome />;
  if (job.stall) return <Stalled />;
  if (job.status === "waiting") return <LimitReached />;
  return job.time.unlikely_to_fit ? <Notice title="This may not fit in the time it has">{<p>{job.time.unlikely_to_fit}</p>}</Notice> : null;
}

/** One change by hand puts every check of a file out of date. That is one thing to do, and not twenty. */
function Unmade({ gaps }: { gaps: readonly Gap[] }) {
  const { job, mayAct } = useProof();
  const rerun = useRerunCheck(job.id);
  const first = gaps[0]!.check_id;
  const again = gaps.every((gap) => job.checks.find((check) => check.id === gap.check_id)?.status === "stale");
  const them = count(gaps.length, "check");
  return (
    <div className={styles.unmade}>
      <p>
        {again
          ? `Something changed after ${them} had been made, so ${gaps.length === 1 ? "it no longer counts" : "they no longer count"}.`
          : `${them} ${gaps.length === 1 ? "has" : "have"} still to be made.`}
      </p>
      {/* The job goes back to its checks for any one of them, and makes all that are due. */}
      {mayAct && first !== null && (
        <Button busy={rerun.isPending} onClick={() => rerun.mutate(first)}>
          {again ? "Check it again" : "Make the checks"}
        </Button>
      )}
      {rerun.error && <Problem error={rerun.error} />}
      <details>
        <summary>{gaps.length === 1 ? "Which one" : "Which ones"}</summary>
        <GapList gaps={gaps} />
      </details>
    </div>
  );
}

function Outcome() {
  const { job } = useProof();
  const { outcome } = job;
  if (!outcome) return null;
  const { found, unmade, idle } = sortGaps(job);
  const accepted = job.checks.filter((check) => check.status === "waived");
  return (
    <section className={styles.outcome} aria-label="How it came out">
      <h2>{outcome.headline}</h2>
      {outcome.summary && <p>{outcome.summary}</p>}
      {found.length > 0 && (
        <>
          <h3>What is missing</h3>
          <GapList gaps={found} />
        </>
      )}
      {idle.length > 0 && (
        <details className={styles.idle}>
          <summary>{`${count(idle.length, "check")} had nothing to look at`}</summary>
          <GapList gaps={idle} />
        </details>
      )}
      {/* Nobody waits for the checks of a job that was stopped, and the server would not make them. */}
      {unmade.length > 0 && job.status !== "cancelled" && <Unmade gaps={unmade} />}
      {(outcome.disclosures.length > 0 || accepted.length > 0) && (
        <ul className={`${styles.facts} quiet small`}>
          {outcome.disclosures.map((each) => (
            <li key={each}>{each}</li>
          ))}
          {accepted.map((check) => (
            <li key={check.id}>{`${check.waived_by ?? "A person"} accepted “${check.name}” as it is: ${check.waived_reason ?? ""}`}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.notice} aria-label={title}>
      <h2>
        <Hatching /> {title}
      </h2>
      {children}
    </section>
  );
}

function Stalled() {
  const { stall } = useProof().job;
  if (!stall) return null;
  return (
    <Notice title={`${numberWord(stall.steps)} ${stall.steps === 1 ? "step" : "steps"} without anything new`}>
      <p>
        {stall.obstacle} {stall.response}
      </p>
      <p className="quiet small">
        Since <When at={stall.since} />. An instruction may help it on, or it can finish with what it has.
      </p>
      <FinishButton />
    </Notice>
  );
}

/** The job's own record does not say that it waits for its limit. The desk does. */
function LimitReached() {
  const { job } = useProof();
  const item = useDesk().data?.attention.find((each) => each.job_id === job.id && (each.kind === "limit" || each.kind === "day_limit"));
  if (!item) return null;
  return (
    <Notice title={item.text}>
      {item.detail && <p>{item.detail}</p>}
      <p className="quiet small">{item.kind === "limit" && "Raise the limit at the foot of this page. "}{job.gaps > 0 && `${count(job.gaps, "gap")} would remain.`}</p>
      <FinishButton />
    </Notice>
  );
}
