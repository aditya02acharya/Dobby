import type { Capability, Gateway, GatewayPreset, Limits, ModelInfo, OrganisationPolicy } from "@/api/contract";
import { formatPrice } from "./money";
import { list } from "./words";

const CAPABILITIES = [
  ["tools", "tools"],
  ["structured_output", "set formats"],
  ["vision", "images"],
  ["reasoning", "reasoning"],
] as const satisfies readonly (readonly [keyof ModelInfo, string])[];

/** Seen here, by a test or in use. Anything else is only somebody's word. */
const isSeen = ({ provenance }: Capability) => provenance === "probe" || provenance === "learned" || provenance === "person";

const sentence = (lead: string, words: readonly string[]) => (words.length > 0 ? `${lead} ${list(words)}.` : null);

/** "Tested here: tools and images. Its gateway says: reasoning. Cannot do: set formats." */
export function capabilityWords(model: ModelInfo): string {
  const those = (test: (capability: Capability) => boolean) => CAPABILITIES.filter(([field]) => test(model[field])).map(([, words]) => words);
  const parts = [
    sentence("Tested here:", those((each) => each.value === true && isSeen(each))),
    sentence("Said to do:", those((each) => each.value === true && !isSeen(each))),
    sentence("Cannot do:", those((each) => each.value === false)),
    sentence("Not known:", those((each) => each.value === null)),
  ];
  return parts.filter(Boolean).join(" ");
}

/** "$3.00 in, $15.00 out" for a million tokens. */
export function priceWords({ input_usd_per_million: input, output_usd_per_million: output }: ModelInfo): string {
  if (input === null || output === null) return "Price not known";
  if (Number(input) === 0 && Number(output) === 0) return "Free";
  return `${formatPrice(input)} in, ${formatPrice(output)} out`;
}

const thousands = new Intl.NumberFormat("en-US");

export function contextWords({ context_tokens: tokens }: ModelInfo): string {
  return tokens === null ? "How much it reads at once is not known" : `Reads ${thousands.format(tokens)} tokens at once`;
}

/** Dobby asks these for providers that do not train, with every request. For others a person has to state it. */
const ASKED_EACH_TIME: ReadonlySet<string> = new Set(["openrouter", "demo"]);

/** Whether a person has to state that a service does not train on what it gets. Nobody does for their own machine. */
export function needsPromise(preset: Pick<GatewayPreset, "key" | "needs_key" | "base_url"> | undefined): boolean {
  if (!preset) return true;
  const ownMachine = !preset.needs_key && preset.base_url !== "";
  return !ownMachine && !ASKED_EACH_TIME.has(preset.key);
}

/** Why a job may not use this model, or null when it may. */
export function whyNot(
  model: ModelInfo,
  organisation: OrganisationPolicy,
  limits: Pick<Limits, "allow_unknown_price">,
  gateway: Pick<Gateway, "no_training" | "preset"> | undefined,
): string | null {
  if (organisation.allowed_models.length > 0 && !organisation.allowed_models.includes(model.ref)) return "Your organisation does not allow it.";
  if (organisation.require_no_training && gateway && !gateway.no_training && !ASKED_EACH_TIME.has(gateway.preset)) {
    return "Your organisation requires a service that does not train on your data, and nobody has stated that this one does not.";
  }
  const priceless = model.input_usd_per_million === null || model.output_usd_per_million === null;
  return priceless && !limits.allow_unknown_price ? "It needs a price before it can work under a limit. Enter one under Setup, Models." : null;
}

export function privacyWords(gateway: Gateway | undefined): string {
  if (!gateway) return "";
  if (gateway.data_policy) return gateway.data_policy;
  return gateway.no_training ? "Asks for providers that do not train on your data." : "Your data may be used for training.";
}

/** The model's name, or the last part of its reference when it is not in the list. */
export function modelName(ref: string, models: readonly ModelInfo[] = []): string {
  return models.find((each) => each.ref === ref)?.name ?? ref.split("/").at(-1) ?? ref;
}
