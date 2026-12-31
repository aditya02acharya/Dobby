import type { Command, CommandCreate, CommandEdit, JobDetail, RoundDetail } from "../src/api/contract.ts";
import { jobRound } from "./build.ts";
import { Refusal } from "./refusal.ts";

// What the server does with rounds and instructions, as far as the pages can tell.

/** A round as it was, put together from what is dated or numbered in the job of now. */
export function roundOf(detail: JobDetail, number: number): RoundDetail {
  const round = detail.rounds.find((each) => each.number === number);
  if (!round) throw new Refusal(404, "not_found", "There is no such round.");
  const until = Date.parse(round.closed_at ?? "9999-12-31");
  const later = new Set(detail.commands.filter((each) => each.round > number).map(({ id }) => id));
  const clauses = detail.brief.clauses
    .filter((line) => line.round <= number)
    .map((line) => Object.assign({}, line, { changed_by: line.changed_by.filter((each) => !later.has(each.command_id)) }));
  const lines = new Set(clauses.map(({ id }) => id));
  const versions = detail.rounds.filter((each) => each.number <= number).flatMap((each) => each.files.map((file) => [file.deliverable_id, file.after] as const));
  return {
    ...round,
    brief: { ...detail.brief, version: number, clauses },
    limits: detail.limits,
    checks: detail.checks.filter((each) => each.clause_id === null || lines.has(each.clause_id)).map((each) => Object.assign({}, each, { status: "passed" })),
    choices: detail.choices,
    conflicts: detail.conflicts,
    versions: Object.fromEntries(versions),
    sources: detail.sources.filter((each) => Date.parse(each.retrieved_at) <= until).map((each) => each.number),
  };
}

export function openRound(detail: JobDetail, command: Command, wanted: CommandCreate, now: string): void {
  const number = detail.round + 1;
  Object.assign(detail.limits, wanted.limits);
  if (wanted.model) detail.model = wanted.model;
  if (wanted.review_model) detail.review_model = wanted.review_model;
  Object.assign(detail, { round: number, status: "queued", phase: "work", activity: "", finished_at: null, outcome: null, verdict: null });
  Object.assign(detail.spend, { round_usd: "0.00", limit_usd: detail.limits.budget_usd });
  Object.assign(detail.time, { round_working_seconds: 0 });
  Object.assign(command, { round: number });
  for (const each of detail.checks) each.status = "stale";
  detail.rounds.push(
    jobRound(number, now, { opened_at: now, status: "open", command_id: command.id, text: command.text, from_round: wanted.from_round ?? null, model: detail.model }),
  );
}

export function changeCommand(detail: JobDetail, id: string | undefined, wanted: CommandEdit): { command: Command; event: string } {
  const command = detail.commands.find((each) => each.id === id);
  if (!command) throw new Refusal(404, "not_found", "There is no such instruction. Reload the job.");
  if (wanted.withdrawn) {
    Object.assign(command, { status: "withdrawn", standing: "withdrawn" });
    for (const line of detail.brief.clauses) line.changed_by = line.changed_by.filter((each) => each.command_id !== id);
    return { command, event: "command.withdrawn" };
  }
  if (wanted.covered) command.standing = "covered";
  return { command, event: "command.covered" };
}
