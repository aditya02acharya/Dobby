import { keepPreviousData, useInfiniteQuery, useMutation, useMutationState, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import type {
  Action,
  ActionDecision,
  Brief,
  Check,
  CheckWaiver,
  ClauseEdit,
  EffectiveLimits,
  JobCard,
  JobCreate,
  JobDetail,
  JobPeople,
  LimitsInput,
  Question,
  QuestionAnswer,
  SourceText,
  SpendEntry,
  TraceEvent,
  Verdict,
  VerdictCreate,
} from "./contract";
import { api } from "./http";
import type { JobFilter } from "./keys";
import { keys } from "./keys";

const PAGE = 40;

/** Everything known about a job. Draw every column of a view from this one object. */
export function useJob(id: string) {
  return useQuery({
    queryKey: keys.jobDetail(id),
    queryFn: ({ signal }) => api.get<JobDetail>(["jobs", id], { signal }),
  });
}

/** Past and present jobs, newest first, a page at a time. */
export function useJobs(filter: JobFilter) {
  return useInfiniteQuery({
    queryKey: keys.jobList(filter),
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      api.get<JobCard[]>(["jobs"], { query: { ...filter, before: pageParam, limit: PAGE }, signal }),
    getNextPageParam: (page) => (page.length === PAGE ? page.at(-1)?.id : undefined),
    placeholderData: keepPreviousData, // the list does not blink while a search is typed
  });
}

const TRACE_PAGE = 500;

/**
 * The job's recorded history, in order. A record is only ever added to, so reading it again asks
 * for what came after the last event here. A running job would otherwise send all of it each time.
 */
export function useTrace(id: string) {
  const client = useQueryClient();
  return useQuery({
    queryKey: keys.trace(id),
    queryFn: ({ signal }) => readTrace(id, client.getQueryData<TraceEvent[]>(keys.trace(id)) ?? [], signal),
  });
}

async function readTrace(id: string, known: TraceEvent[], signal: AbortSignal): Promise<TraceEvent[]> {
  const query = { after: known.at(-1)?.seq ?? 0, limit: TRACE_PAGE };
  const page = await api.get<TraceEvent[]>(["jobs", id, "trace"], { query, signal });
  const events = page.length > 0 ? known.concat(page) : known;
  return page.length < TRACE_PAGE ? events : readTrace(id, events, signal);
}

export function useSpend(id: string) {
  return useQuery({
    queryKey: keys.spend(id),
    queryFn: ({ signal }) => api.get<SpendEntry[]>(["jobs", id, "spend"], { signal }),
  });
}

/** The stored text of a source, to show a passage in its place. */
export function useSourceText(job: string, source: string | undefined) {
  return useQuery({
    queryKey: keys.source(job, source ?? ""),
    queryFn: ({ signal }) => api.get<SourceText>(["jobs", job, "sources", source ?? ""], { signal }),
    enabled: source !== undefined,
  });
}

/** `crypto.randomUUID` is missing when Dobby is opened by plain http from another computer. */
function newKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** Pressing again after no answer came does not start a second job, unless the request was changed. */
export function useCreateJob() {
  const client = useQueryClient();
  const attempt = useRef({ content: "", key: "" });
  return useMutation({
    mutationFn: (job: JobCreate) => {
      const content = JSON.stringify(job);
      if (attempt.current.content !== content) attempt.current = { content, key: newKey() };
      return api.post<JobDetail>(["jobs"], job, { idempotencyKey: attempt.current.key });
    },
    onSuccess: (job) => {
      attempt.current = { content: "", key: "" };
      client.setQueryData(keys.jobDetail(job.id), job);
      void client.invalidateQueries({ queryKey: keys.desk });
      void client.invalidateQueries({ queryKey: keys.jobs });
    },
  });
}

export function useDeleteJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(["jobs", id]),
    onSuccess: (_, id) => {
      client.removeQueries({ queryKey: keys.job(id) });
      void client.invalidateQueries({ queryKey: keys.desk });
      void client.invalidateQueries({ queryKey: keys.jobs });
    },
  });
}

/** For a change to one job. The whole job is read again, so that no part of a view is left behind. */
function useJobChange<Input, Result>(id: string, send: (input: Input) => Promise<Result>, mutationKey?: readonly string[]) {
  const client = useQueryClient();
  return useMutation({
    ...(mutationKey && { mutationKey }),
    mutationFn: send,
    // Also after a failure: a refused decision usually means that this page was out of date.
    onSettled: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.job(id) }),
        client.invalidateQueries({ queryKey: keys.desk }),
      ]),
  });
}

/** Leave out `clauseId` to add a clause. `{ confirm: true }` makes an assumption the person's own. */
export function useEditClause(job: string) {
  return useJobChange(job, ({ clauseId, edit }: { clauseId?: string; edit: ClauseEdit }) =>
    clauseId === undefined
      ? api.post<Brief>(["jobs", job, "clauses"], edit)
      : api.patch<Brief>(["jobs", job, "clauses", clauseId], edit),
  );
}

const limitsKey = (job: string) => ["change-limits", job];

export function useChangeLimits(job: string) {
  return useJobChange(job, (limits: LimitsInput) => api.patch<EffectiveLimits>(["jobs", job, "limits"], limits), limitsKey(job));
}

/** Why the last change of a limit was refused. Each limit is changed where it is printed, and all of them share one place to say so. */
export function useLimitsProblem(job: string): Error | null {
  const attempts = useMutationState({ filters: { mutationKey: limitsKey(job) }, select: ({ state }) => state.error });
  return attempts.at(-1) ?? null;
}

export function useChangeModel(job: string) {
  return useJobChange(job, (models: { model?: string; review_model?: string }) =>
    api.patch<JobDetail>(["jobs", job, "model"], models),
  );
}

/** Replaces everyone who was let in. Whoever is left out loses sight of the job. */
export function useShareJob(job: string) {
  return useJobChange(job, (people: JobPeople) => api.put<JobDetail>(["jobs", job, "people"], people));
}

export function useAnswerQuestion(job: string) {
  return useJobChange(job, ({ questionId, ...answer }: QuestionAnswer & { questionId: string }) =>
    api.post<Question>(["jobs", job, "questions", questionId, "answer"], answer),
  );
}

/** Approves or refuses exactly the bytes behind `fingerprint`. A 409 means that they have changed. */
export function useDecideAction(job: string) {
  return useJobChange(job, ({ actionId, ...decision }: ActionDecision & { actionId: string }) =>
    api.post<Action>(["jobs", job, "actions", actionId, "decision"], decision),
  );
}

/** Settles an action whose outcome nobody could confirm: did it happen or not? */
export function useResolveAction(job: string) {
  return useJobChange(job, ({ actionId, ...answer }: { actionId: string; happened: boolean; note?: string }) =>
    api.post<Action>(["jobs", job, "actions", actionId, "resolve"], { note: "", ...answer }),
  );
}

export function useWaiveCheck(job: string) {
  return useJobChange(job, ({ checkId, ...waiver }: CheckWaiver & { checkId: string }) =>
    api.post<Check>(["jobs", job, "checks", checkId, "waive"], waiver),
  );
}

/** Makes a check again, for example after what it needs was down. The worker does it. */
export function useRerunCheck(job: string) {
  return useJobChange(job, (check: string) => api.post<Check>(["jobs", job, "checks", check, "rerun"]));
}

export function useGiveVerdict(job: string) {
  return useJobChange(job, (verdict: VerdictCreate) => api.put<Verdict>(["jobs", job, "verdict"], verdict));
}
