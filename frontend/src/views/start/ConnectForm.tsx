import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useSaveGateway, useSettings } from "@/api/setup";
import { Button } from "@/components/Button";
import { Choices, TextField, Tick } from "@/components/Field";
import { Problem } from "@/components/Said";
import { hostOf } from "@/views/setup/gateways/address";
import styles from "./StartView.module.css";
import { Step } from "./Step";

export interface ConnectFormProps {
  presets: readonly GatewayPreset[];
  /** One that is stored already, to correct. */
  stored: Gateway | undefined;
  onConnected: () => void;
}

/** Which service, and its key. Sending it stores the service and tests it at once. */
export function ConnectForm({ presets, stored, onConnected }: ConnectFormProps) {
  const save = useSaveGateway();
  const [key, setKey] = useState(stored?.preset ?? presets[0]?.key ?? "custom");
  const preset = presets.find((each) => each.key === key);
  const [address, setAddress] = useState(stored?.base_url ?? preset?.base_url ?? "");
  const [apiKey, setApiKey] = useState("");
  // Only a person can state this about somebody else's service, so it is not filled in for them.
  const [stated, setStated] = useState(stored?.no_training ?? false);
  const [tried, setTried] = useState(false);

  // The server gives a stored key to the same address only.
  const keyKept = stored !== undefined && stored.key_hint !== "" && hostOf(stored.base_url) === hostOf(address);
  const problems = {
    address: hostOf(address) === "" ? "Paste the address of the service, such as https://models.example.com/v1." : null,
    key: preset?.needs_key && apiKey.trim() === "" && !keyKept ? "Paste the key that this service gave you." : null,
  };
  const ownMachine = preset !== undefined && !preset.needs_key && preset.base_url !== "";
  const asksForPromise = !ownMachine && key !== "openrouter"; // Dobby asks OpenRouter for it with every request
  const isRequired = useSettings().data?.organisation.require_no_training ?? false;
  // The address of a well-known service is right as it is. One on somebody's own machine may differ.
  const fixed = preset?.base_url.startsWith("https:") ?? false;
  const failure = save.error ?? (save.data ?? stored)?.status_detail;

  const choose = (next: string) => {
    setKey(next);
    setAddress(presets.find((each) => each.key === next)?.base_url ?? "");
    setApiKey("");
    setTried(false);
    save.reset();
  };

  const submit = () => {
    setTried(true);
    if (save.isPending || problems.address || problems.key) return;
    const gateway = { name: preset?.name ?? "Gateway", preset: key, base_url: address.trim(), api_key: apiKey.trim() || null, no_training: !asksForPromise || stated };
    afterwards(save.mutateAsync({ ...(stored && { id: stored.id }), gateway }), ({ status }) => {
      if (status === "ok") onConnected();
    });
  };

  return (
    <form
      className={styles.form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <Step number={1} title="Which service?">
        <div className={styles.services}>
          <Choices legend="Service" hideLegend value={key} onChange={choose} options={presets.map((each) => ({ value: each.key, label: each.name }))} />
        </div>
        {preset?.note && <p className={styles.note}>{preset.note}</p>}
        {preset?.warning && <p className={styles.warning}>{preset.warning}</p>}
      </Step>
      <Step number={2} title={preset?.needs_key ? "Your key" : "Its address"}>
        {!fixed && (
          <TextField
            label="Address"
            inputMode="url"
            spellCheck={false}
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            problem={tried ? problems.address : null}
          />
        )}
        <TextField
          label={preset?.needs_key ? `${preset.name} key` : "Key, if it asks for one"}
          type="password"
          autoComplete="off"
          value={apiKey}
          onChange={(event) => setApiKey(event.target.value)}
          problem={tried ? problems.key : null}
          hint={keyKept && apiKey === "" ? `The stored key ends in ${stored.key_hint}. Leave this empty to keep it.` : "It is stored encrypted, and never shown again."}
        />
        {asksForPromise && (
          <Tick
            label="This service does not train on what I send"
            hint={`Dobby cannot check it, so look at its terms.${isRequired ? " Your organisation requires it: without it, no job can use this service." : ""}`}
            checked={stated}
            onChange={(event) => setStated(event.target.checked)}
          />
        )}
        {failure && !save.isPending && <Problem error={typeof failure === "string" ? new Error(failure) : failure} />}
        <Button type="submit" look="ink" busy={save.isPending}>
          {save.isPending ? "Asking it for its models" : failure ? "Test it again" : "Connect and test it"}
        </Button>
      </Step>
      <Step number={3} title="Choose a model" waiting>
        <p>Its models appear here when the service has answered.</p>
      </Step>
    </form>
  );
}
