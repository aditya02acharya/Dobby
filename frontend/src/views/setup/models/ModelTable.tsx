import { useState } from "react";
import type { ModelInfo, Settings } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { formatPrice } from "@/lib/money";
import { isKnown, rolesOf } from "./ability";
import styles from "./Models.module.css";

/** Gateways list hundreds. More than this says nothing at a glance, and searching is quicker. */
const AT_FIRST = 12;

const thousands = new Intl.NumberFormat("en-US");

export interface ModelTableProps {
  models: readonly ModelInfo[];
  settings: Settings;
  /** Somebody asked for these, so the first of them are shown whether or not they were ever used. */
  searching: boolean;
  open: string | null;
  onOpen: (ref: string) => void;
}

export function ModelTable({ models, settings, searching, open, onOpen }: ModelTableProps) {
  const [all, setAll] = useState(false);
  const known = searching ? models : models.filter((each) => isKnown(each, settings));
  const shown = all ? models : (known.length > 0 ? known : models).slice(0, AT_FIRST);
  return (
    <>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col" className={styles.number}>
              Reads at once
            </th>
            <th scope="col" className={styles.number}>
              In, per million
            </th>
            <th scope="col" className={styles.number}>
              Out, per million
            </th>
          </tr>
        </thead>
        <tbody>
          {shown.map((model) => (
            <tr key={model.ref} data-open={model.ref === open || undefined} data-off={!model.enabled || undefined}>
              <th scope="row">
                <button type="button" aria-expanded={model.ref === open} onClick={() => onOpen(model.ref)}>
                  {model.name}
                </button>
                <span>{under(model, settings)}</span>
              </th>
              <td className={styles.number} data-label="Reads at once">
                {model.context_tokens === null ? "Not known" : thousands.format(model.context_tokens)}
              </td>
              <td className={styles.number} data-label="In, per million">
                <Price amount={model.input_usd_per_million} />
              </td>
              <td className={styles.number} data-label="Out, per million">
                <Price amount={model.output_usd_per_million} />
                {model.price_provenance === "person" && <span>set by you</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {models.length > shown.length && <TextButton onClick={() => setAll(true)}>{`Show all ${models.length} models`}</TextButton>}
    </>
  );
}

function under(model: ModelInfo, settings: Settings): string {
  const parts = [
    model.gateway_name,
    model.enabled ? rolesOf(model.ref, settings) : "Switched off",
    model.tools.value === false && "Cannot use tools",
    model.vision.value === false && "Cannot see images",
  ];
  return parts.filter(Boolean).join(". ");
}

function Price({ amount }: { amount: string | null }) {
  return amount === null ? "Not known" : formatPrice(amount);
}
