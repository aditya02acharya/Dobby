import { useState } from "react";
import type { Gateway, ModelInfo, Settings } from "@/api/contract";
import { useModels, useSaveSettings, useSettings } from "@/api/setup";
import { Button } from "@/components/Button";
import { Tick } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { ModelPicker } from "@/components/ModelPicker";
import { Problem } from "@/components/Said";
import { capabilityWords, contextWords, priceWords } from "@/lib/models";
import styles from "./StartView.module.css";
import { Step } from "./Step";

/** The last step. When it is saved, the desk is ready and opens by itself. */
export function PickModel({ gateway }: { gateway: Gateway }) {
  const settings = useSettings();
  const models = useModels("", gateway.id);
  return (
    <Step number={3} title="Choose a model">
      <Loaded query={settings} reading="Reading the settings">
        {(now) => (
          <Loaded query={models} reading="Reading its models">
            {(offered) => <Choice gateway={gateway} settings={now} models={offered} />}
          </Loaded>
        )}
      </Loaded>
    </Step>
  );
}

const hasPrice = (model: ModelInfo) => model.input_usd_per_million !== null && model.output_usd_per_million !== null;

function Choice({ gateway, settings, models }: { gateway: Gateway; settings: Settings; models: readonly ModelInfo[] }) {
  const save = useSaveSettings();
  const [ref, setRef] = useState<string | null>(null);
  const [unpriced, setUnpriced] = useState(settings.defaults.allow_unknown_price);
  const [tried, setTried] = useState(false);
  const chosen = models.find((each) => each.ref === ref);

  const submit = () => {
    setTried(true);
    if (!chosen) return;
    save.mutate({ ...settings, default_model: chosen.ref, defaults: { ...settings.defaults, allow_unknown_price: unpriced } });
  };

  return (
    <>
      <p className={styles.sentence}>
        Dobby uses{" "}
        <ModelPicker
          label="Model that does the work"
          value={ref}
          usual={null}
          models={models}
          gateways={[gateway]}
          organisation={settings.organisation}
          limits={{ allow_unknown_price: unpriced }}
          onChange={setRef}
        />
        , unless a job says otherwise.
      </p>
      {chosen ? (
        <p className="quiet small">{`${priceWords(chosen)}${hasPrice(chosen) ? " for a million tokens" : ""}. ${contextWords(chosen)}. ${capabilityWords(chosen)}`}</p>
      ) : (
        <p className="quiet small">Jobs need a model that can use tools. A larger one makes fewer mistakes and costs more.</p>
      )}
      {!models.some(hasPrice) && (
        <Tick
          label="Allow models whose price is not known"
          hint="This service publishes no prices. Dobby then cannot tell what a job costs, or stop it at an amount of money."
          checked={unpriced}
          onChange={(event) => {
            setUnpriced(event.target.checked);
            if (!event.target.checked) setRef(null);
          }}
        />
      )}
      {tried && !chosen && <Problem error={new Error("Choose a model first.")} />}
      {save.error && <Problem error={save.error} />}
      <Button look="ink" busy={save.isPending} onClick={submit}>
        Use this model and open the desk
      </Button>
    </>
  );
}
