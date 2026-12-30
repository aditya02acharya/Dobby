import { useEffect, useRef } from "react";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useGateways, useModels, useSaveSettings, useSettings } from "@/api/setup";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import { Roles } from "../models/Roles";
import styles from "./Provider.module.css";
import { Steps } from "./Steps";
import { stepsOf, wantsNames } from "./trial";
import { TryModel } from "./TryModel";

/** After the test: what worked, a model to try, and which model does what from now on. */
export function Connected({ gateway, preset, onDone }: { gateway: Gateway; preset: GatewayPreset | undefined; onDone: () => void }) {
  const words = useRef<HTMLDivElement>(null);
  useEffect(() => words.current?.focus(), []);
  const steps = stepsOf(gateway);
  return (
    <div className={styles.connected}>
      <div ref={words} tabIndex={-1} className={styles.heard}>
        {steps.length > 0 ? <Steps steps={steps} /> : <p>Its address and key are stored. Only a question to one of its models can show whether they work.</p>}
        {/* Where models are named by hand, the next lines say so themselves. */}
        {gateway.status_detail && !wantsNames(gateway, preset) && <p className="quiet small">{gateway.status_detail}</p>}
      </div>
      <section className={styles.part} aria-labelledby="try-model">
        <h3 id="try-model">Try a model</h3>
        <TryModel gateway={gateway} preset={preset} />
      </section>
      <WhoDoesWhat />
      <Button className={styles.done} onClick={onDone}>
        Done
      </Button>
    </div>
  );
}

function WhoDoesWhat() {
  const settings = useSettings().data;
  const models = useModels().data ?? [];
  const gateways = useGateways().data ?? [];
  const save = useSaveSettings();
  if (!settings || models.length === 0) return null;
  return (
    <section className={styles.part} aria-labelledby="who-does-what">
      <h3 id="who-does-what">Who does what</h3>
      <div className={styles.who}>
        <Roles settings={settings} models={models} gateways={gateways} onChange={(next) => save.mutate(next)} />
      </div>
      {save.error && <Problem error={save.error} />}
    </section>
  );
}
