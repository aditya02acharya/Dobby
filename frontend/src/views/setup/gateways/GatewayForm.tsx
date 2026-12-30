import { useState } from "react";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useSaveGateway } from "@/api/setup";
import { Button } from "@/components/Button";
import { SelectField, TextArea, TextField, Tick } from "@/components/Field";
import { Problem } from "@/components/Said";
import { needsPromise } from "@/lib/models";
import { hostOf } from "@/lib/sites";
import styles from "../Setup.module.css";
import { readHeaders, writeHeaders } from "./address";

export interface GatewayFormProps {
  presets: readonly GatewayPreset[];
  /** Leave it out to add one. */
  gateway?: Gateway | undefined;
  onDone: () => void;
}

export function GatewayForm({ presets, gateway, onDone }: GatewayFormProps) {
  const save = useSaveGateway();
  const [key, setKey] = useState(gateway?.preset ?? presets[0]?.key ?? "custom");
  const preset = presets.find((each) => each.key === key);
  const [name, setName] = useState(gateway?.name ?? preset?.name ?? "");
  const [address, setAddress] = useState(gateway?.base_url ?? preset?.base_url ?? "");
  const [apiKey, setApiKey] = useState("");
  // Only a person can state this about somebody else’s service, so it is not filled in for them.
  const [stated, setStated] = useState(gateway?.no_training ?? null);
  const noTraining = stated ?? !needsPromise(preset);
  const [zeroRetention, setZeroRetention] = useState(gateway?.zero_retention ?? false);
  const [headers, setHeaders] = useState(writeHeaders(gateway?.headers ?? {}));
  const [tried, setTried] = useState(false);

  const choose = (next: string) => {
    const [from, to] = [preset, presets.find((each) => each.key === next)];
    setKey(next);
    setStated(null);
    // What the person wrote stays. What the last choice filled in is replaced.
    if (name === "" || name === from?.name) setName(to?.name ?? "");
    if (address === "" || address === from?.base_url) setAddress(to?.base_url ?? "");
  };

  const moved = gateway !== undefined && hostOf(address) !== hostOf(gateway.base_url);
  const keyMissing = apiKey === "" && (gateway === undefined || moved) && (preset?.needs_key ?? false);
  const readable = readHeaders(headers);
  const problems = {
    name: name.trim() === "" ? "Give it a name, so that you know it in lists." : null,
    address: hostOf(address) === "" ? "Paste the address of the gateway, such as https://openrouter.ai/api/v1." : null,
    key: keyMissing ? (moved ? "Enter the key again, because the address is a different one." : "This gateway needs a key.") : null,
    headers: "problem" in readable ? readable.problem : null,
  };

  return (
    <form
      className={styles.form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (save.isPending || "problem" in readable || Object.values(problems).some((problem) => problem !== null)) return;
        save.mutate(
          {
            ...(gateway && { id: gateway.id }),
            gateway: {
              name: name.trim(),
              preset: key,
              base_url: address.trim(),
              api_key: apiKey === "" ? null : apiKey,
              headers: readable.headers,
              no_training: noTraining,
              zero_retention: zeroRetention,
            },
          },
          { onSuccess: onDone },
        );
      }}
    >
      <SelectField
        label="Service"
        hint={preset?.note}
        value={key}
        onChange={choose}
        options={presets.map((each) => ({ value: each.key, label: each.name }))}
      />
      {preset?.warning && <p className={styles.warning}>{preset.warning}</p>}
      <TextField label="Name" value={name} maxLength={100} onChange={(event) => setName(event.target.value)} problem={tried ? problems.name : null} />
      <TextField
        label="Address"
        inputMode="url"
        value={address}
        spellCheck={false}
        onChange={(event) => setAddress(event.target.value)}
        problem={tried ? problems.address : null}
      />
      <TextField
        label="Key"
        type="password"
        autoComplete="off"
        value={apiKey}
        onChange={(event) => setApiKey(event.target.value)}
        problem={tried || moved ? problems.key : null}
        hint={keyHint(moved ? undefined : gateway, preset)}
      />
      <fieldset className={styles.group}>
        <legend>Your data</legend>
        <Tick
          label="It is not used to train models"
          hint={
            key === "openrouter"
              ? "Dobby asks for this with every request, and OpenRouter leaves out providers that do not agree."
              : "You state this. Dobby cannot check it, and relies on it when it chooses a model."
          }
          checked={noTraining}
          onChange={(event) => setStated(event.target.checked)}
        />
        <Tick
          label="Nothing is kept after answering"
          hint={key === "openrouter" ? "Fewer providers agree to this, so there are fewer models." : "You state this too."}
          checked={zeroRetention}
          onChange={(event) => setZeroRetention(event.target.checked)}
        />
      </fieldset>
      <details className={styles.more} open={headers !== "" || undefined}>
        <summary>Headers that your gateway asks for</summary>
        <TextArea
          label="Headers"
          hint="One on each line, such as X-Team: Fleet. Keys belong in the field above, because these are stored as they are."
          rows={2}
          spellCheck={false}
          value={headers}
          onChange={(event) => setHeaders(event.target.value)}
          problem={tried ? problems.headers : null}
        />
      </details>
      {save.error && <Problem error={save.error} />}
      <Button type="submit" look="ink" busy={save.isPending}>
        {save.isPending ? "Testing it" : gateway ? "Save and test it" : "Add it and test it"}
      </Button>
    </form>
  );
}

function keyHint(gateway: Gateway | undefined, preset: GatewayPreset | undefined): string {
  const stored = "It is stored encrypted, and never shown again.";
  if (gateway?.key_hint) return `The stored key ends in ${gateway.key_hint}. Leave this empty to keep it.`;
  return preset?.needs_key ? stored : `Leave this empty if it asks for none. ${stored}`;
}
