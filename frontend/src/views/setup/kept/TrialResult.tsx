import type { Trial } from "@/api/contract";
import { useModels } from "@/api/setup";
import { modelName } from "@/lib/models";
import styles from "./Kept.module.css";
import { conclusionWords, progressWords } from "./trial";

/** What came of doing the same small tasks with and without a sentence, as it is. */
export function TrialResult({ trial }: { trial: Trial }) {
  const models = useModels().data ?? [];
  return (
    <div className={styles.trial}>
      <h4>{conclusionWords(trial)}</h4>
      <p className="small">{trial.status === "running" ? progressWords(trial) : trial.explanation}</p>
      {trial.status !== "running" && trial.model && (
        <p className="quiet small">{`Tried with ${modelName(trial.model, models)}.`}</p>
      )}
    </div>
  );
}
