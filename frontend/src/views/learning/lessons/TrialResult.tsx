import type { Trial } from "@/api/contract";
import { useModels } from "@/api/setup";
import { When } from "@/components/When";
import { modelName } from "@/lib/models";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import styles from "./Lessons.module.css";
import { conclusionWords } from "./trial";

/** What came of doing the same tasks with and without a lesson. */
export function TrialResult({ trial }: { trial: Trial }) {
  const models = useModels();
  return (
    <div className={styles.trial}>
      <h4>{conclusionWords(trial)}</h4>
      <Tasks trial={trial} />
      {trial.status === "running" ? (
        <p className="small">{trial.cases === 0 ? "It has not finished a task yet." : `${count(trial.cases, "task")} done so far, ${trial.better} better and ${trial.worse} worse.`}</p>
      ) : (
        <>
          <p className="small">{trial.explanation}</p>
          <p className="quiet small">
            {trial.status === "done" && `The tasks cost ${formatMoney(trial.baseline_cost_usd)} without it and ${formatMoney(trial.candidate_cost_usd)} with it. `}
            Tried with {modelName(trial.model, models.data ?? [])}, <When at={trial.at} />.
          </p>
        </>
      )}
    </div>
  );
}

const SIDES = ["better", "same", "worse"] as const;

/** One mark for each task. */
function Tasks({ trial }: { trial: Trial }) {
  if (trial.cases === 0) return null;
  return (
    <div className={styles.tasks} role="img" aria-label={`${trial.better} better, ${trial.same} the same, ${trial.worse} worse`}>
      {SIDES.flatMap((side) => Array.from({ length: trial[side] }, (_, index) => <i key={`${side}${index}`} data-went={side} />))}
    </div>
  );
}

export function TasksKey() {
  return (
    <p className={`small ${styles.key}`}>
      <span>
        <i data-went="better" /> Better with it
      </span>
      <span>
        <i data-went="same" /> The same
      </span>
      <span>
        <i data-went="worse" /> Worse with it
      </span>
    </p>
  );
}
