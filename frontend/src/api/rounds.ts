import { useQuery } from "@tanstack/react-query";
import type { Command, CommandEdit, RoundDetail, Strand } from "./contract";
import { api } from "./http";
import { useJobChange } from "./jobs";
import { keys } from "./keys";

/** An earlier round of a job as it was when it ended. */
export function useRound(job: string, number: number | undefined) {
  return useQuery({
    queryKey: keys.round(job, number ?? 0),
    queryFn: ({ signal }) => api.get<RoundDetail>(["jobs", job, "rounds", String(number)], { signal }),
    enabled: number !== undefined,
  });
}

/** Takes an instruction back, or says that the brief has it now. */
export function useChangeCommand(job: string) {
  return useJobChange(job, ({ commandId, ...edit }: Partial<CommandEdit> & { commandId: string }) =>
    api.patch<Command>(["jobs", job, "commands", commandId], edit),
  );
}

/** Ends one assistant. Dobby gets what it has found. */
export function useStopAssistant(job: string) {
  return useJobChange(job, (strand: string) => api.post<Strand>(["jobs", job, "strands", strand, "stop"]));
}
