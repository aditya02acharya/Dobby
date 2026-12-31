import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import { useChangeModel, useJob } from "@/api/jobs";
import { useGateways, useModels, useSettings } from "@/api/setup";
import { ButtonLink } from "@/components/Button";
import { ModelPicker } from "@/components/ModelPicker";
import { modelName } from "@/lib/models";
import { Ask } from "@/views/job/digest/Ask";
import { plainAnswer } from "@/views/job/digest/answers";
import { Finish } from "./Finish";
import type { NeedProps } from "./Needs";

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
  if (!job || !present || !settings || !models || !gateways) {
    return (
      <>
        {item.detail && <p>{item.detail}</p>}
        {!job && (
          <ButtonLink to="/jobs/$id" params={{ id }}>
            Open the job
          </ButtonLink>
        )}
      </>
    );
  }
  const ways = [
    ...(chosen ? [{ ...plainAnswer(`Go on with ${modelName(chosen, models)}`, "It works on from where it stands."), model: chosen }] : []),
    { ...plainAnswer(`Try ${modelName(present, models)} again`, "The work waits until it answers."), model: present },
  ];
  return (
    <Ask
      ask={{ id: `model ${id}`, look_for: item.detail, answers: ways }}
      busy={change.isPending}
      error={change.error}
      ownWords={false}
      onAnswer={({ answer: number }) => {
        const { model } = ways[number ?? 0]!;
        afterwards(goOnWith(model), () => onSettled(model === present ? `${modelName(present, models)} is tried again.` : `${modelName(model, models)} goes on with it.`));
      }}
      under={
        <span>
          Or go on with{" "}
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
          .
          {/* One that waits for a model has nobody to finish it. */}
          {item.kind === "outage" && (
            <>
              {" "}
              <Finish job={id} onSettled={onSettled} />
            </>
          )}
        </span>
      }
    />
  );
}
