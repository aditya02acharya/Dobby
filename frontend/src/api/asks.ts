import { useQueryClient } from "@tanstack/react-query";
import type { AskAnswer, Command, JobDetail, RoundCreate } from "./contract";
import { api } from "./http";
import { useJobChange } from "./jobs";
import { keys } from "./keys";

// What a person decides about a result. An answer is kept, and nothing starts before `useStartChanges`.

export function useAnswerAsk(job: string) {
  const client = useQueryClient();
  return useJobChange(job, async ({ askId, ...answer }: AskAnswer & { askId: string }) =>
    client.setQueryData(keys.jobDetail(job), await api.post<JobDetail>(["jobs", job, "asks", askId, "answer"], answer)),
  );
}

export function useUndoAnswer(job: string) {
  const client = useQueryClient();
  return useJobChange(job, async (askId: string) =>
    client.setQueryData(keys.jobDetail(job), await api.delete<JobDetail>(["jobs", job, "asks", askId, "answer"])),
  );
}

/** One round for everything that was decided and all that is still to do. */
export function useStartChanges(job: string) {
  return useJobChange(job, (round: RoundCreate) => api.post<Command>(["jobs", job, "changes"], round));
}
