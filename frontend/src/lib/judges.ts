import type { Check, ModelInfo } from "@/api/contract";
import { modelName } from "./models";
import { count } from "./time";

/** "43 checks passed. Quarry 2 judged 11 of them." The rest a program decided. */
export function judgedWords(passed: readonly Pick<Check, "reviewer" | "same_model_review">[], models: readonly ModelInfo[] = []): string {
  const judges = new Map<string, number>();
  for (const { reviewer, same_model_review: own } of passed) {
    if (!reviewer) continue;
    const name = `${modelName(reviewer, models)}${own ? ", which did the work," : ""}`;
    judges.set(name, (judges.get(name) ?? 0) + 1);
  }
  const all = passed.length;
  const share = (part: number) => (all === 1 ? "it" : part === all ? "all of them" : `${part} of them`);
  return [`${count(all, "check")} passed.`, ...[...judges].map(([name, part]) => `${name} judged ${share(part)}.`)].join(" ");
}
