import type { Gateway, GatewayPreset } from "@/api/contract";
import { Connect, ProviderForm } from "../setup/gateways/Connect";
import { Service } from "../setup/gateways/Service";
import { useProvider } from "../setup/gateways/useProvider";
import styles from "./StartView.module.css";
import { Step } from "./Step";

export interface ConnectFormProps {
  presets: readonly GatewayPreset[];
  /** One that is stored already, to correct. */
  stored: Gateway | undefined;
  onConnected: () => void;
}

/** What the person has, and what is missing beside it. Sending it stores the service and tests it at once. */
export function ConnectForm({ presets, stored, onConnected }: ConnectFormProps) {
  const provider = useProvider({ presets, stored, onConnected });
  return (
    <ProviderForm provider={provider} className={styles.form}>
      <Step number={1} title="What do you have?">
        <Service provider={provider} />
      </Step>
      <Step number={2} title="Connect it" waiting={!provider.preset}>
        {provider.preset ? <Connect provider={provider} /> : <p>Dobby asks for whatever is missing, and tests it.</p>}
      </Step>
      <Step number={3} title="Choose a model" waiting>
        <p>Its models appear here when the service has answered.</p>
      </Step>
    </ProviderForm>
  );
}
