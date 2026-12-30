import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  LearningReport,
  Memory,
  MemoryRevert,
  MemoryVersion,
  MemoryWrite,
  PromptActivate,
  PromptVersion,
  Trial,
} from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useMemory() {
  return useQuery({
    queryKey: keys.memory,
    queryFn: ({ signal }) => api.get<Memory[]>(["memory"], { signal }),
    // An event says that a trial has begun or ended, and none how far it is.
    refetchInterval: ({ state }) => (state.data?.some((each) => each.trial?.status === "running") ? 10_000 : false),
  });
}

function useMemoryChange<Input, Result>(send: (input: Input) => Promise<Result>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.memory }),
        client.invalidateQueries({ queryKey: keys.desk }),
      ]),
  });
}

/** Leave out `id` to add one. */
export function useSaveMemory() {
  return useMemoryChange(({ id, memory }: { id?: string; memory: MemoryWrite }) =>
    id === undefined ? api.post<Memory>(["memory"], memory) : api.put<Memory>(["memory", id], memory),
  );
}

export function useDeleteMemory() {
  return useMemoryChange((id: string) => api.delete(["memory", id]));
}

/** Tries a lesson on unfamiliar tasks, with and without it, at equal budgets. */
export function useTrialMemory() {
  return useMemoryChange((id: string) => api.post<Memory>(["memory", id, "trial"]));
}

/** How a memory read before each change. */
export function useMemoryVersions(id: string | undefined) {
  return useQuery({
    queryKey: [...keys.memory, id, "versions"],
    queryFn: ({ signal }) => api.get<MemoryVersion[]>(["memory", id ?? "", "versions"], { signal }),
    enabled: id !== undefined,
  });
}

export function useRevertMemory() {
  return useMemoryChange(({ id, ...revert }: MemoryRevert & { id: string }) =>
    api.post<Memory>(["memory", id, "revert"], revert),
  );
}

export function useLearningReport() {
  return useQuery({
    queryKey: keys.learning,
    queryFn: ({ signal }) => api.get<LearningReport>(["learning"], { signal }),
  });
}

export function usePrompts() {
  return useQuery({
    queryKey: keys.prompts,
    queryFn: ({ signal }) => api.get<PromptVersion[]>(["prompts"], { signal }),
  });
}

/** How other wordings compared with those in use, the latest first. Rejected ones are only here. */
export function usePromptTrials() {
  return useQuery({
    queryKey: keys.promptTrials,
    queryFn: ({ signal }) => api.get<Trial[]>(["prompts", "trials"], { signal }),
  });
}

/** Naming the shipped version goes back to it. */
export function useActivatePrompt() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ name, ...choice }: PromptActivate & { name: string }) =>
      api.post<PromptVersion[]>(["prompts", name, "activate"], choice),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.prompts }),
  });
}
