import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  Kept,
  KeptRevert,
  KeptVersion,
  KeptWrite,
  LearningReport,
  PromptActivate,
  PromptVersion,
  SuggestionAnswer,
  Trial,
} from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useKept() {
  return useQuery({
    queryKey: keys.kept,
    queryFn: ({ signal }) => api.get<Kept[]>(["kept"], { signal }),
    // An event says that a trial has begun or ended, and none how far it is.
    refetchInterval: ({ state }) => (state.data?.some((each) => each.trial?.status === "running") ? 10_000 : false),
  });
}

function useKeptChange<Input>(send: (input: Input) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({ mutationFn: send, onSuccess: () => client.invalidateQueries({ queryKey: keys.kept }) });
}

/** Leave out `id` to add one. */
export function useSaveKept() {
  return useKeptChange(({ id, write }: { id?: string; write: KeptWrite }) =>
    id === undefined ? api.post<Kept>(["kept"], write) : api.put<Kept>(["kept", id], write),
  );
}

export function useForget() {
  return useKeptChange((id: string) => api.delete(["kept", id]));
}

/** For everybody's jobs. It is tried on small tasks first, and then an owner decides. */
export function useOffer() {
  return useKeptChange(({ id, offered }: { id: string; offered: boolean }) =>
    offered ? api.post<Kept>(["kept", id, "offer"]) : api.delete(["kept", id, "offer"]),
  );
}

export function useShare() {
  return useKeptChange(({ id, shared }: { id: string; shared: boolean }) =>
    shared ? api.post<Kept>(["kept", id, "share"]) : api.delete(["kept", id, "share"]),
  );
}

/** How a sentence read before each change. */
export function useKeptVersions(id: string) {
  return useQuery({
    queryKey: [...keys.kept, id, "versions"],
    queryFn: ({ signal }) => api.get<KeptVersion[]>(["kept", id, "versions"], { signal }),
  });
}

export function useRevertKept() {
  return useKeptChange(({ id, ...revert }: KeptRevert & { id: string }) => api.post<Kept>(["kept", id, "revert"], revert));
}

/** Yes or no to what Dobby would keep from a job. */
export function useAnswerSuggestion(job: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (answer: SuggestionAnswer) => api.post(["jobs", job, "suggestion"], answer),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: keys.job(job) }), client.invalidateQueries({ queryKey: keys.kept })]),
  });
}

/** Not in this job. Later ones go by it as before. */
export function useNotHere(job: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (kept: string) => api.delete(["jobs", job, "kept", kept]),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.job(job) }),
  });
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
