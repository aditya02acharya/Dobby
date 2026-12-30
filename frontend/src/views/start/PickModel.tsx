import { useState } from "react";
import type { Gateway, GatewayPreset, ModelInfo, Settings } from "@/api/contract";
import { useModels, useProbeModel, useSaveSettings, useSettings } from "@/api/setup";
import { Button } from "@/components/Button";
import { Tick } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { ModelPicker } from "@/components/ModelPicker";
import { Problem } from "@/components/Said";
import { capabilityWords, contextWords, priceWords } from "@/lib/models";
import { wantsNames } from "../setup/gateways/trial";
import { Trial, TryModel } from "../setup/gateways/TryModel";
import styles from "./StartView.module.css";
import { Step } from "./Step";

/** The last step. When it is saved, the desk is ready and opens by itself. */
export function PickModel({ gateways, presets }: { gateways: readonly Gateway[]; presets: readonly GatewayPreset[] }) {
  const settings = useSettings();
  const models = useModels();
  return (
    <Step number={3} title="Choose a model">
      <Loaded query={settings} reading="Reading the settings">
        {(now) => (
          <Loaded query={models} reading="Reading its models">
            {(offered) => (
              <Choice gateways={gateways} presets={presets} settings={now} models={offered.filter((each) => gateways.some(({ id }) => id === each.gateway_id))} />
            )}
          </Loaded>
        )}
      </Loaded>
    </Step>
  );
}

const hasPrice = (model: ModelInfo) => model.input_usd_per_million !== null && model.output_usd_per_million !== null;

interface ChoiceProps {
  gateways: readonly Gateway[];
  presets: readonly GatewayPreset[];
  settings: Settings;
  models: readonly ModelInfo[];
}

function Choice({ gateways, presets, settings, models }: ChoiceProps) {
  const save = useSaveSettings();
  const probe = useProbeModel();
  const [ref, setRef] = useState<string | null>(null);
  const [judge, setJudge] = useState<string | null>(null);
  const [unpriced, setUnpriced] = useState(settings.defaults.allow_unknown_price);
  const [tried, setTried] = useState(false);
  const chosen = models.find((each) => each.ref === ref);
  const offered = { models, gateways, organisation: settings.organisation, limits: { allow_unknown_price: unpriced } };
  const presetOf = (gateway: Gateway) => presets.find(({ key }) => key === gateway.preset);
  // Said for each service: that one publishes its prices does not help with another.
  const priceless = gateways.some(({ id }) => {
    const its = models.filter((each) => each.gateway_id === id);
    return its.length > 0 && !its.some(hasPrice);
  });
  const pick = (next: string | null) => {
    probe.reset();
    setRef(next);
  };
  const naming = gateways.filter((each) => wantsNames(each, presetOf(each)));

  const submit = () => {
    setTried(true);
    if (!chosen) return;
    save.mutate({ ...settings, default_model: chosen.ref, review_model: judge ?? settings.review_model, defaults: { ...settings.defaults, allow_unknown_price: unpriced } });
  };

  return (
    <>
      {naming.map((each) => (
        <TryModel key={each.id} gateway={each} preset={presetOf(each)} onNamed={setRef} />
      ))}
      {models.length > 0 && (
        <p className={styles.sentence}>
          Dobby uses <ModelPicker {...offered} label="Model that does the work" value={ref} usual={null} onChange={pick} />
          {gateways.length > 1 && (
            <>
              {" "}
              for the work, and{" "}
              <ModelPicker {...offered} label="Model that judges the evidence" value={judge} usual={null} without="the same model" onChange={setJudge} /> to
              judge the evidence
            </>
          )}
          , unless a job says otherwise.
        </p>
      )}
      {chosen ? (
        <p className="quiet small">{`${priceWords(chosen)}${hasPrice(chosen) ? " for a million tokens" : ""}. ${contextWords(chosen)}. ${capabilityWords(chosen)}`}</p>
      ) : (
        <p className="quiet small">Jobs need a model that can use tools. A larger one makes fewer mistakes and costs more.</p>
      )}
      {chosen && !naming.some(({ id }) => id === chosen.gateway_id) && (
        <>
          <Button size="lesser" busy={probe.isPending} onClick={() => probe.mutate(chosen.ref)}>
            {probe.isPending ? "Asking it" : "Try it with a tiny question first"}
          </Button>
          <Trial key={chosen.ref} probe={probe} />
        </>
      )}
      {priceless && (
        <Tick
          label="Allow models whose price is not known"
          hint={`No price is known for ${gateways.length > 1 ? "the models of one of these services" : "its models"}. Dobby then cannot tell what a job costs, or stop it at an amount of money.`}
          checked={unpriced}
          onChange={(event) => {
            setUnpriced(event.target.checked);
            if (event.target.checked) return;
            setRef(null);
            setJudge(null);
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
