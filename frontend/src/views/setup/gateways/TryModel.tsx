import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { Gateway, GatewayPreset, ModelInfo } from "@/api/contract";
import { useAddModel, useEditModel, useModels, useProbeModel, useSettings } from "@/api/setup";
import { Button, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { ModelPicker } from "@/components/ModelPicker";
import { Problem, Said } from "@/components/Said";
import styles from "./Provider.module.css";
import { Steps } from "./Steps";
import { didAnswer, trialOf, wantsNames } from "./trial";

export interface TryModelProps {
  gateway: Gateway;
  preset: GatewayPreset | undefined;
  /** Called with a model that was just named, so that the page can offer it. */
  onNamed?: (ref: string) => void;
}

/** A tiny answer from one model, which shows more than any list: that the key may use it, and what it can do. */
export function TryModel({ gateway, preset, onNamed }: TryModelProps) {
  const models = useModels("", gateway.id).data ?? [];
  const settings = useSettings().data;
  const [picked, setPicked] = useState<string | null>(null);
  const probe = useProbeModel();
  const byName = wantsNames(gateway, preset);

  if (byName) return <NameModel gateway={gateway} preset={preset} probe={probe} onNamed={onNamed} />;
  if (!settings || models.length === 0) return null;
  return (
    <div className={styles.try}>
      <p>
        Try{" "}
        <ModelPicker
          label="Model to try"
          value={picked}
          usual={null}
          models={models}
          gateways={[gateway]}
          organisation={settings.organisation}
          limits={{ allow_unknown_price: true }}
          onChange={(ref) => {
            probe.reset();
            setPicked(ref);
          }}
        />{" "}
        with about five tiny questions, which {gateway.name} charges for.
      </p>
      <Button size="lesser" busy={probe.isPending} disabled={picked === null} onClick={() => picked && probe.mutate(picked)}>
        {probe.isPending ? "Asking it" : "Ask it now"}
      </Button>
      <Trial probe={probe} />
    </div>
  );
}

type Probe = ReturnType<typeof useProbeModel>;

export function Trial({ probe }: { probe: Probe }) {
  if (probe.isPending) return <Said>Asking it. This can take a minute.</Said>;
  if (probe.error) return <Problem error={probe.error} />;
  if (!probe.data) return null;
  return (
    <div role="status">
      <Steps steps={trialOf(probe.data)} />
    </div>
  );
}

const CALLED: Record<string, { label: string; hint: string }> = {
  azure: { label: "Name of the deployment", hint: "Not the model's own name, but the one you gave its deployment in Azure." },
  vertex: { label: "Name of the model", hint: "With its maker in front, as in the Model Garden, such as google/gemini-3.8-flash." },
  "bedrock-runtime": { label: "Id of the model", hint: "As it stands in the AWS documentation." },
};

interface NameModelProps extends TryModelProps {
  probe: Probe;
}

function NameModel({ gateway, preset, probe, onNamed }: NameModelProps) {
  const add = useAddModel();
  const [name, setName] = useState("");
  const [tried, setTried] = useState(false);
  const words = CALLED[preset?.key ?? ""] ?? { label: "Name of the model", hint: `As ${gateway.name} calls it.` };
  const busy = add.isPending || probe.isPending;
  const submit = () => {
    setTried(true);
    if (busy || name.trim() === "") return;
    probe.reset();
    afterwards(add.mutateAsync({ gateway: gateway.id, name: name.trim() }), ({ ref }) => {
      onNamed?.(ref);
      afterwards(probe.mutateAsync(ref), () => undefined);
    });
  };
  return (
    <div className={styles.try}>
      <p>{gateway.name} does not say which models you have, so add those that you use by name.</p>
      <TextField
        label={words.label}
        hint={words.hint}
        autoComplete="off"
        spellCheck={false}
        value={name}
        onChange={(event) => setName(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault(); // it may stand in the form of something larger
          submit();
        }}
        problem={tried && name.trim() === "" ? "Write its name first." : null}
      />
      <Button size="lesser" busy={busy} onClick={submit}>
        {busy ? "Trying it" : "Add it and try it"}
      </Button>
      <p className="quiet small">{`Trying it is about five tiny questions, which ${gateway.name} charges for.`}</p>
      {add.error && <Problem error={add.error} />}
      <Trial probe={probe} />
      {probe.data && !didAnswer(trialOf(probe.data)) && <Unwanted key={probe.data.ref} model={probe.data} />}
    </div>
  );
}

/** A name that nothing answers to is not left among those to choose from, unless the person wants it there. */
function Unwanted({ model }: { model: ModelInfo }) {
  const edit = useEditModel();
  if (edit.isSuccess) return <Said>{model.name} is switched off, and no job can use it.</Said>;
  return (
    <p>
      {model.name} is in your list all the same.{" "}
      <TextButton onClick={() => edit.mutate({ ref: model.ref, edit: { enabled: false } })}>Switch it off</TextButton>
      {edit.error && <Problem error={edit.error} />}
    </p>
  );
}
