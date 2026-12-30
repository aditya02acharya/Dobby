import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { StandingWork, StandingWrite } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useStanding() {
  return useQuery({
    queryKey: keys.standing,
    queryFn: ({ signal }) => api.get<StandingWork[]>(["standing"], { signal }),
  });
}

function useStandingChange<Input, Result>(send: (input: Input) => Promise<Result>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.standing }),
        client.invalidateQueries({ queryKey: keys.desk }),
      ]),
  });
}

/** Leave out `id` to create one. */
export function useSaveStanding() {
  return useStandingChange(({ id, work }: { id?: string; work: StandingWrite }) =>
    id === undefined ? api.post<StandingWork>(["standing"], work) : api.put<StandingWork>(["standing", id], work),
  );
}

export function useDeleteStanding() {
  return useStandingChange((id: string) => api.delete(["standing", id]));
}

/** Takes out an answer that holds for later runs. They are numbered from 1, as they are listed. */
export function useForgetAnswer() {
  return useStandingChange(({ id, question }: { id: string; question: string }) => api.delete(["standing", id, "answers"], { query: { question } }));
}

export function useRunStanding() {
  return useStandingChange((id: string) => api.post<StandingWork>(["standing", id, "run"]));
}
