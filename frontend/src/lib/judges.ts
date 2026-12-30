import type { ModelInfo } from "@/api/contract";

/** "Judged by Quarry 2, not the writer". The same model judging its own work is not a second opinion. */
export function judgeWords(record: { reviewer: string; same_model_review: boolean }, models: readonly ModelInfo[] = []): string {
  const name = modelWords(record.reviewer, models);
  return record.same_model_review ? `Judged by ${name}, which also wrote it` : `Judged by ${name}, not the writer`;
}

/** A model's name, or the last part of its reference when the list does not have it. */
export function modelWords(ref: string, models: readonly ModelInfo[] = []): string {
  return models.find((model) => model.ref === ref)?.name ?? ref.split("/").at(-1) ?? ref;
}
