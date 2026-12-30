import type { GatewayPreset, SignInMethod } from "@/api/contract";
import { Choices, Field } from "@/components/Field";
import styles from "./Provider.module.css";

/** Those that most people come with. The rest are one step away, and a pasted address finds them too. */
const FIRST = ["anthropic", "openai", "gemini", "azure", "bedrock", "vertex", "openrouter", "custom"];
const REST = "rest";

export interface ServiceChoiceProps {
  presets: readonly GatewayPreset[];
  /** Offers only those that are signed in to in this way, when that is all that is known. */
  method: SignInMethod | null;
  value: string | null;
  onChange: (key: string) => void;
}

export function ServiceChoice({ presets, method, value, onChange }: ServiceChoiceProps) {
  const fitting = method === null ? presets : presets.filter((each) => each.sign_ins?.includes(method));
  const first = FIRST.flatMap((key) => fitting.find((each) => each.key === key) ?? []);
  const rest = fitting.filter((each) => !first.includes(each));
  const inRest = rest.some((each) => each.key === value);
  const own = rest.filter((each) => each.on_own_machine);
  const other = rest.filter((each) => !each.on_own_machine);
  return (
    <div className={styles.services}>
      <Choices
        legend="Which service?"
        value={inRest ? REST : value}
        onChange={(key) => onChange(key === REST ? (own[0] ?? rest[0]!).key : key)}
        options={[
          ...first.map((each) => ({ value: each.key, label: each.name })),
          ...(rest.length > 0 ? [{ value: REST, label: own.length > 0 ? "A model on your own computer, or another service" : "Another service" }] : []),
        ]}
      />
      {inRest && (
        <Field label="Its name">
          {(control) => (
            <select {...control} value={value ?? ""} onChange={(event) => onChange(event.target.value)}>
              {own.length > 0 && <Group label="On your own computer or network" presets={own} />}
              <Group label="Other services" presets={other} />
            </select>
          )}
        </Field>
      )}
    </div>
  );
}

function Group({ label, presets }: { label: string; presets: readonly GatewayPreset[] }) {
  return (
    <optgroup label={label}>
      {presets.map((each) => (
        <option key={each.key} value={each.key}>
          {each.name}
        </option>
      ))}
    </optgroup>
  );
}
