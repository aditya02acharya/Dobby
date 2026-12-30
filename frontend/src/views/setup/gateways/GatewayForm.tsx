import type { Gateway, GatewayPreset } from "@/api/contract";
import setup from "../Setup.module.css";
import { Connect, ProviderForm } from "./Connect";
import { Service } from "./Service";
import { useProvider } from "./useProvider";

export interface GatewayFormProps {
  presets: readonly GatewayPreset[];
  /** Leave it out to add one. */
  gateway?: Gateway | undefined;
  /** It is stored, and it answered. */
  onConnected: (gateway: Gateway) => void;
}

export function GatewayForm({ presets, gateway, onConnected }: GatewayFormProps) {
  const provider = useProvider({ presets, stored: gateway, onConnected });
  return (
    <ProviderForm provider={provider} className={setup.form}>
      <Service provider={provider} />
      <Connect provider={provider} />
    </ProviderForm>
  );
}
