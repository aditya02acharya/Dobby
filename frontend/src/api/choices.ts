import type { Choice, ImportanceChange } from "./contract";
import { api, apiPath } from "./http";
import { useJobChange } from "./jobs";

/** How much something counts for this person. The answer is the choice as it comes out now. */
export function useSetImportance(job: string, choice: string) {
  return useJobChange(job, (change: ImportanceChange) => api.patch<Choice>(["jobs", job, "choices", choice], change));
}

export const choiceWorkbook = (job: string, choice: string): string => apiPath(["jobs", job, "choices", choice, "workbook"]);
