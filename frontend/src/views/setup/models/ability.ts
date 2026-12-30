import type { Capability, ModelInfo, Settings } from "@/api/contract";

export type AbilityField = "tools" | "parallel_tools" | "structured_output" | "vision" | "reasoning";

export const ABILITIES: readonly { field: AbilityField; label: string; short: string }[] = [
  { field: "tools", label: "Uses tools", short: "Tools" },
  { field: "parallel_tools", label: "Several tools at once", short: "Several" },
  { field: "structured_output", label: "Answers in a set format", short: "Set format" },
  { field: "vision", label: "Sees images", short: "Images" },
  { field: "reasoning", label: "Reasons before it answers", short: "Reasoning" },
];

export type Standing = "tested" | "said" | "unknown";

const SEEN = new Set<Capability["provenance"]>(["probe", "learned", "person"]);

/** Whether Dobby has seen it itself, or only read about it. */
export function standingOf({ value, provenance }: Capability): Standing {
  if (value === null) return "unknown";
  return SEEN.has(provenance) ? "tested" : "said";
}

const yesNo = (value: boolean | null): string | null => (value === null ? null : value ? "Yes" : "No");

/** What was written about it, and what happened when Dobby tried. Either may be missing. */
export function evidence(capability: Capability): { said: string | null; found: string | null; disagree: boolean } {
  const seen = standingOf(capability) === "tested";
  const said = yesNo(capability.said);
  const found = seen ? yesNo(capability.value) : null;
  return { said, found, disagree: said !== null && found !== null && said !== found };
}

/** What a model does by default, for the line under its name. */
export function rolesOf(ref: string, settings: Settings): string {
  const roles = [
    ref === settings.default_model && "Does the work",
    ref === settings.review_model && "Judges the evidence",
    ref === settings.small_model && "Sorts and summarises",
  ];
  return roles.filter(Boolean).join(". ");
}

/** The models in use first, then the tested ones, then the rest by name. Switched off is last. */
export function inOrder(models: readonly ModelInfo[], settings: Settings): ModelInfo[] {
  const used = [settings.default_model, settings.review_model, settings.small_model];
  const rank = (model: ModelInfo) => {
    if (used.includes(model.ref)) return used.indexOf(model.ref);
    if (!model.enabled) return 9;
    return model.probed_at === null ? 8 : 7;
  };
  return models.toSorted((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
}
