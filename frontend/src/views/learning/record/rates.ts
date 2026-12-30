import type { LearningReport, Rate } from "@/api/contract";
import { count } from "@/lib/time";
import { kindWords } from "@/lib/words";

export interface Row {
  name: string;
  /** Part of the row above it. */
  within: boolean;
  rate: Rate;
}

const percent = (share: number): string => `${Math.round(share * 100)}%`;

export function workRows(rates: readonly Rate[], nameOf: (model: string) => string): Row[] {
  return rates.map((rate) => {
    const { model, deliverable_kind: kind } = rate;
    if (kind !== "") return { name: kind in kindWords ? kindWords[kind as keyof typeof kindWords] : kind, within: true, rate };
    return { name: model === "" ? rate.label : nameOf(model), within: false, rate };
  });
}

/** "learn@2" is the second version of what proposes lessons. */
export function improverRows(rates: readonly Rate[]): Row[] {
  return rates.map((rate) => ({ name: `Version ${rate.version.split("@").at(-1)}, ${rate.on}`, within: false, rate }));
}

/** "71% to 89%", or null where the server gives no interval because there is too little to go by. */
export function rangeWords({ low, high }: Rate): string | null {
  return low === null || high === null ? null : `${percent(low)} to ${percent(high)}`;
}

export function openingWords({ verified_completion }: LearningReport): string {
  const all = verified_completion.find((each) => each.model === "");
  if (!all || all.total === 0) return "Nobody has judged a finished job yet, so there is nothing to say about how well Dobby works.";
  const facts = `People judged ${count(all.total, "finished job")}. Of these, ${all.successes} ${all.successes === 1 ? "was" : "were"} complete and right`;
  if (all.low === null || all.high === null) return `${facts}. That is too little evidence for a rate.`;
  return `${facts}, which is ${percent(all.successes / all.total)}. With this many jobs, the true rate is probably between ${percent(all.low)} and ${percent(all.high)}.`;
}
