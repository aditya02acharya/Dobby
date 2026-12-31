import type { JobDetail } from "@/api/contract";
import { clock, count } from "@/lib/time";
import styles from "./ReplayView.module.css";
import type { Round } from "./stages";

/** Nothing on the way to show: it was asked, and it was answered. */
export function Plain({ job, round }: { job: JobDetail; round: Round }) {
  const [stage] = round.stages;
  const made = stage?.made[0];
  if (!stage || !made) return null;
  const seconds = Math.round((Date.parse(round.ended?.at ?? made.at) - Date.parse(job.created_at)) / 1000);
  const took = seconds < 60 ? count(seconds, "second") : count(Math.round(seconds / 60), "minute");
  return (
    <p className={styles.plain}>
      {`Asked at ${clock(job.created_at)}, and done in one go ${took} later. `}
      {stage.passed > 0 && `${count(stage.passed, "check")} passed.`}
    </p>
  );
}
