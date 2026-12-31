import { useMutation, useMutationState, useQueryClient } from "@tanstack/react-query";
import type { Command, CommandCreate } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

/** One line of the ledger under the brief: something the person told Dobby, and what became of it. */
export interface LedgerEntry {
  id: string;
  command: Pick<CommandCreate, "kind" | "timing" | "text" | "clause_id" | "deliverable_id" | "passage" | "places" | "strand_id">;
  /** What the server says of it. Null while it is on its way. */
  stored: Command | null;
  /** Letters of what came with it. Empty while it is on its way. */
  materials: readonly string[];
  /** `sending` and `not_sent` are this page's own; the others are the server's. */
  state: "sending" | "not_sent" | Command["status"];
  at: string | number;
  /** When the job took it into account. */
  appliedAt: string | null;
  problem: string | null;
}

const sendKey = (job: string) => ["send-command", job];

/** Instruct, pause, resume, finish, stop or reopen a job. */
export function useSendCommand(job: string) {
  const client = useQueryClient();
  return useMutation({
    mutationKey: sendKey(job),
    mutationFn: (command: CommandCreate) => api.post<Command>(["jobs", job, "commands"], command),
    onMutate: (command) => {
      // Sent again, so the ledger no longer says of the last attempt that it was not sent.
      const attempts = client.getMutationCache();
      for (const failed of attempts.findAll({ mutationKey: sendKey(job), status: "error" })) {
        if (JSON.stringify(failed.state.variables) === JSON.stringify(command)) attempts.remove(failed);
      }
    },
    onSuccess: () =>
      Promise.all([
        client.invalidateQueries({ queryKey: keys.job(job) }),
        client.invalidateQueries({ queryKey: keys.desk }),
      ]),
  });
}

/**
 * The job's commands, oldest first, with those this page is still sending.
 *
 * An instruction shows at once as "Sending". It becomes "Received" only when the server has
 * stored it, because that word is a promise.
 */
export function useLedger(job: string, stored: readonly Command[]): LedgerEntry[] {
  const attempts = useMutationState({
    filters: { mutationKey: sendKey(job) },
    select: ({ state }) => ({
      command: state.variables as CommandCreate,
      result: state.data as Command | undefined,
      failed: state.status === "error" ? (state.error?.message ?? "It was not sent.") : null,
      at: state.submittedAt,
    }),
  });
  const known = new Set(stored.map((command) => command.id));
  const pending = attempts
    .filter(({ result }) => !result || !known.has(result.id))
    .map(({ command, result, failed, at }): LedgerEntry => ({
      id: result?.id ?? `local-${at}`,
      stored: result ?? null,
      command,
      state: result?.status ?? (failed === null ? "sending" : "not_sent"),
      at,
      materials: result?.materials ?? [],
      appliedAt: null,
      problem: failed,
    }));
  const settled = stored.map((command): LedgerEntry => ({
    id: command.id,
    stored: command,
    command,
    state: command.status,
    at: command.at,
    materials: command.materials,
    appliedAt: command.applied_at,
    problem: null,
  }));
  return [...settled, ...pending];
}
