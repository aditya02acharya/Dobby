import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import { useChangeModel, useJob } from "@/api/jobs";
import { useGateways, useModels, useSettings } from "@/api/setup";
import { ButtonLink, Button } from "@/components/Button";
import { ModelPicker } from "@/components/ModelPicker";
import { Problem } from "@/components/Said";
import { modelName } from "@/lib/models";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/** The model of a job cannot go on, or has not answered for a while. Another takes over only when a person says so. */
export function ModelNeed({ item, onSettled }: NeedProps) {
  const id = item.job_id ?? "";
  const job = useJob(id).data;
  const settings = useSettings().data;
  const models = useModels().data;
  const gateways = useGateways().data;
  const change = useChangeModel(id);
  const [chosen, setChosen] = useState<string | null>(null);
  // While the work is checked, the model that cannot go on is the one that checks.
  const checks = job?.phase === "check";
  const present = checks ? (job.review_model ?? settings?.review_model ?? job.model) : job?.model;
  const goOnWith = (model: string) => change.mutateAsync(checks ? { review_model: model } : { model });
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      {job && present && settings && models && gateways && (
        <>
          <p>
            Go on with{" "}
            <ModelPicker
              label="Model to go on with"
              value={chosen}
              usual={null}
              models={models.filter((each) => each.ref !== present)}
              gateways={gateways}
              organisation={settings.organisation}
              limits={job.limits}
              onChange={setChosen}
            />
            , or stay with {modelName(present, models)} and try it again.
          </p>
          <div className={styles.acts}>
            <Button
              busy={change.isPending}
              disabled={chosen === null}
              onClick={() => chosen && afterwards(goOnWith(chosen), () => onSettled(`${modelName(chosen, models)} goes on with it.`))}
            >
              {chosen === null ? "Choose a model first" : `Go on with ${modelName(chosen, models)}`}
            </Button>
            <Button
              busy={change.isPending}
              onClick={() => afterwards(goOnWith(present), () => onSettled(`${modelName(present, models)} is tried again.`))}
            >
              {`Try ${modelName(present, models)} again`}
            </Button>
          </div>
        </>
      )}
      {!job && (
        <ButtonLink to="/jobs/$id" params={{ id }}>
          Open the job
        </ButtonLink>
      )}
      {change.error && <Problem error={change.error} />}
    </>
  );
}
