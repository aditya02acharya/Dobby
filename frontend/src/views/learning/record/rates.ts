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

/** The server's labels are "All work", a model, or a model and a kind of work after a comma. */
export function workRows(rates: readonly Rate[], nameOf: (model: string) => string): Row[] {
  return rates.map((rate) => {
    const [model = "", kind] = rate.label.split(", ");
    if (kind !== undefined) return { name: kind in kindWords ? kindWords[kind as keyof typeof kindWords] : kind, within: true, rate };
    return { name: model === "All work" ? model : nameOf(model), within: false, rate };
  });
}

/** "learn@2, same problems for every version" is the second version of what proposes lessons. */
export function improverRows(rates: readonly Rate[]): Row[] {
  return rates.map((rate) => {
    const [, version, on] = /^\w+@([^,]+), (.+)$/.exec(rate.label) ?? [];
    return { name: version === undefined ? rate.label : `Version ${version}, ${on}`, within: false, rate };
  });
}

/** "71% to 89%", or null where the server gives no interval because there is too little to go by. */
export function rangeWords({ low, high }: Rate): string | null {
  return low === null || high === null ? null : `${percent(low)} to ${percent(high)}`;
}

export function openingWords({ verified_completion }: LearningReport): string {
  const all = verified_completion.find((each) => each.label === "All work");
  if (!all || all.total === 0) return "Nobody has judged a finished job yet, so there is nothing to say about how well Dobby works.";
  const facts = `People judged ${count(all.total, "finished job")}. Of these, ${all.successes} ${all.successes === 1 ? "was" : "were"} complete and right`;
  if (all.low === null || all.high === null) return `${facts}. That is too little evidence for a rate.`;
  return `${facts}, which is ${percent(all.successes / all.total)}. With this many jobs, the true rate is probably between ${percent(all.low)} and ${percent(all.high)}.`;
}
