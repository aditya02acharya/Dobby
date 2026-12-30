import type { ModelInfo } from "@/api/contract";
import { modelName } from "./models";

/** "Judged by Quarry 2, not the writer". The same model judging its own work is not a second opinion. */
export function judgeWords(record: { reviewer: string; same_model_review: boolean }, models: readonly ModelInfo[] = []): string {
  const name = modelName(record.reviewer, models);
  return record.same_model_review ? `Judged by ${name}, which also wrote it` : `Judged by ${name}, not the writer`;
}
