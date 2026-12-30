import { Select } from "@base-ui/react/select";
import { useState } from "react";
import type { Gateway, Limits, ModelInfo, OrganisationPolicy } from "@/api/contract";
import { capabilityWords, contextWords, modelName, priceWords, privacyWords, whyNot } from "@/lib/models";
import { count } from "@/lib/time";
import blank from "./Blank.module.css";
import styles from "./ModelPicker.module.css";

export interface ModelPickerProps {
  /** Says what the model is for: "Model that does the work". */
  label: string;
  /** Null follows `usual`. */
  value: string | null;
  usual: string | null;
  /** Shown, and offered as the first choice, when no usual model is set. */
  without?: string;
  models: readonly ModelInfo[];
  gateways: readonly Gateway[];
  organisation: OrganisationPolicy;
  limits: Pick<Limits, "allow_unknown_price">;
  /** Null when the usual one is chosen again. */
  onChange: (ref: string | null) => void;
}

/** The model's name, and its gateway where another one has a model of the same name. */
function nameAmong(ref: string, models: readonly ModelInfo[]): string {
  const name = modelName(ref, models);
  const one = models.find((each) => each.ref === ref);
  return one && models.some((each) => each.ref !== ref && each.name === name) ? `${name} at ${one.gateway_name}` : name;
}

/** Stands for "no model of its own". A model's reference always has a gateway in it. */
const NONE = "none";

/** A blank in a sentence that holds a model. It opens a list to search, with what each costs and can do. */
export function ModelPicker({ label, value, usual, without, onChange, ...lists }: ModelPickerProps) {
  const [query, setQuery] = useState("");
  const { contains } = Select.useFilter();
  const current = value ?? usual;
  const usable = lists.models.filter((each) => each.enabled);
  const found = usable.filter((each) => contains(`${each.name} ${each.model_id} ${each.gateway_name}`, query));
  const off = lists.models.length - usable.length;
  const words = current === null ? (without ?? "choose a model") : nameAmong(current, lists.models);

  return (
    <Select.FilterProvider filter={null} value={query} onValueChange={setQuery}>
      <Select.Root
        value={current ?? NONE}
        onValueChange={(next) => onChange(next === NONE || next === usual ? null : next)}
        onOpenChange={(open) => !open && setQuery("")}
      >
        <Select.Trigger className={`${blank["blank"]} ${styles.trigger}`} data-set={value !== null || undefined} aria-label={`${label}: ${words}`}>
          {words}
        </Select.Trigger>
        <Select.Portal>
          <Select.Positioner className={styles.positioner} sideOffset={6} collisionPadding={12} align="start" alignItemWithTrigger={false}>
            <Select.Popup className={styles.popup}>
              <Select.Input className={styles.search} aria-label="Search models" placeholder="Search by name or gateway" />
              <Select.Empty className={styles.empty}>No model has this name.</Select.Empty>
              <Select.List className={styles.list} aria-label={label}>
                {without && query === "" && (
                  <Select.Item value={NONE} className={styles.model}>
                    <Chosen />
                    <Select.ItemText className={styles.name}>{without}</Select.ItemText>
                  </Select.Item>
                )}
                {groupsOf(found).map(({ id, name, models }) => {
                  const gateway = lists.gateways.find((each) => each.id === id);
                  return (
                    <Select.Group key={id}>
                      <Select.GroupLabel className={styles.gateway}>
                        <strong>{name}.</strong> {privacyWords(gateway)}
                      </Select.GroupLabel>
                      {models.map((each) => (
                        <Model key={each.ref} model={each} obstacle={whyNot(each, lists.organisation, lists.limits, gateway)} usual={each.ref === usual} />
                      ))}
                    </Select.Group>
                  );
                })}
              </Select.List>
              <p className={styles.foot}>
                Prices are for a million tokens.{off > 0 && ` ${count(off, "model is", "models are")} turned off under Setup.`}
              </p>
            </Select.Popup>
          </Select.Positioner>
        </Select.Portal>
      </Select.Root>
    </Select.FilterProvider>
  );
}

function Model({ model, obstacle, usual }: { model: ModelInfo; obstacle: string | null; usual: boolean }) {
  return (
    <Select.Item value={model.ref} label={model.name} disabled={obstacle !== null} className={styles.model}>
      <Chosen />
      <span className={styles.name}>
        <Select.ItemText render={<span />}>{model.name}</Select.ItemText>
        {usual && <span className="quiet small"> Your usual one</span>}
      </span>
      <span className={styles.price}>{priceWords(model)}</span>
      <span className={styles.about}>{obstacle ?? `${contextWords(model)}. ${capabilityWords(model)}`}</span>
    </Select.Item>
  );
}

function Chosen() {
  return (
    <Select.ItemIndicator className={styles.chosen}>
      <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
        <path d="m1.5 6.5 3 3 6-7" />
      </svg>
    </Select.ItemIndicator>
  );
}

function groupsOf(models: readonly ModelInfo[]): { id: string; name: string; models: ModelInfo[] }[] {
  const groups = new Map<string, { id: string; name: string; models: ModelInfo[] }>();
  for (const model of models) {
    const group = groups.get(model.gateway_id) ?? { id: model.gateway_id, name: model.gateway_name, models: [] };
    group.models.push(model);
    groups.set(model.gateway_id, group);
  }
  return [...groups.values()];
}
