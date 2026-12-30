import type { JobDetail, SpendEntry, SpendPurpose, TraceEvent } from "../src/api/contract.ts";
import { WRITER } from "./build.ts";

type Unnumbered = Omit<TraceEvent, "seq">;

/** Makes a job's recorded history out of the job itself, so that the two always agree. Types and data are the engine's. */
export function traceOf(job: JobDetail): TraceEvent[] {
  const events: Unnumbered[] = [];
  const add = (type: string, moment: string | null, data: TraceEvent["data"] = {}, actor = "agent") => {
    if (moment) events.push({ job_id: job.id, type, actor, at: moment, data });
  };
  add("job.created", job.created_at, {}, job.requested_by);
  if (job.status !== "queued") add("job.status", job.created_at, { status: "running", waiting_for: null });
  if (job.brief.version > 0) add("brief.changed", after(job.created_at, 1), { version: 1 });
  for (const source of job.sources) {
    const { id, number, title, kind, url } = source;
    add("source.added", source.retrieved_at, { source_id: id, number, kind, title, url });
  }
  for (const claim of job.claims) {
    const found = foundAt(job, claim);
    add("claim.added", found, { claim_id: claim.id, number: claim.number, kind: claim.kind });
    for (const { id, support } of claim.evidence) {
      if (support !== "not_judged") add("claim.reviewed", after(found, 6), { claim_id: claim.id, number: claim.number, evidence_id: id, support }, "reviewer");
    }
  }
  for (const conflict of job.conflicts) add("conflict.found", after(foundAt(job, job.claims.find((claim) => conflict.claim_ids.includes(claim.id))), 2), { conflict_id: conflict.id });
  for (const question of job.questions) {
    add("question.asked", question.asked_at, { question_id: question.id, asked: question.asked, text: question.text });
    add("question.answered", question.answered_at, { question_id: question.id }, job.requested_by);
  }
  for (const { id, text, at, by } of job.decisions) add("decision", at, { id, text }, by);
  for (const { id, text, at } of job.milestones) add("milestone", at, { id, text });
  for (const command of job.commands) {
    add("command.received", command.at, { command_id: command.id, kind: command.kind }, command.by);
    add("command.applied", command.applied_at, { command_id: command.id, kind: command.kind, step: command.applied_at_step }, command.by);
  }
  for (const { id, title, filename, versions } of job.deliverables) {
    for (const { number, author, note, created_at } of versions) {
      add("deliverable.version", created_at, { deliverable_id: id, title, filename, version: number, author, note }, author);
    }
  }
  for (const { id, name, status, summary, deliverable_id, clause_id, version, ran_at } of job.checks) {
    if (ran_at) add("check.started", after(ran_at, -1), { check_id: id });
    add("check.finished", ran_at, { check_id: id, name, status, summary, deliverable_id, clause_id, version });
  }
  for (const { id, title, status, proposed_at, decided_at, decided_by } of job.actions) {
    add("action.proposed", proposed_at, { action_id: id, status: "proposed", title });
    if (decided_by) add("action.decided", decided_at, { action_id: id, status, title }, decided_by);
  }
  if (job.stall) add("stall.entered", job.stall.since, { level: "change_approach", obstacle: job.stall.obstacle, steps: job.stall.steps });
  if (job.outcome) add("outcome", job.finished_at, { status: job.outcome.status, headline: job.outcome.headline, round: 1, gaps: job.outcome.gaps.length });
  add("job.status", job.finished_at, { status: job.status, waiting_for: null });

  const last = events.reduce((latest, { at }) => (at > latest ? at : latest), job.created_at);
  events.push(...spendEvents(job, last), ...stepEvents(job, last));
  return events
    .toSorted((a, b) => a.at.localeCompare(b.at))
    .map((event, index) => Object.assign({ seq: index + 1 }, event));
}

/** A claim is written down a little after the source it comes from was read. */
function foundAt(job: JobDetail, claim: JobDetail["claims"][number] | undefined): string {
  const from = new Set(claim?.evidence.map((passage) => passage.source_id));
  const read = job.sources.filter((source) => from.has(source.id)).map((source) => source.retrieved_at);
  const inputs = job.claims.filter((each) => claim?.inputs.includes(each.number));
  return after([job.created_at, ...read, ...inputs.map((each) => foundAt(job, each))].toSorted().at(-1)!, 4);
}

const CALLS = 4;

/** What each purpose cost, in a few calls spread over the job's life. */
function spendEvents(job: JobDetail, last: string): Unnumbered[] {
  const from = Date.parse(job.created_at);
  const step = (Date.parse(last) - from) / (CALLS + 1);
  return Object.entries(job.spend.by_purpose).flatMap(([purpose, amount], row) =>
    Array.from({ length: CALLS }, (_, index) => ({
      job_id: job.id,
      type: "spend",
      actor: "agent",
      at: new Date(from + step * (index + 1) + row * 1_000).toISOString(),
      data: { entry_id: `sp_${purpose}_${index}`, purpose, model: WRITER, strand_id: null, usd: (Number(amount) / CALLS).toFixed(6), basis: "reported" },
    })),
  );
}

/** The engine works in steps. An instruction says at which one it was applied, so the steps lead up to it. */
function stepEvents(job: JobDetail, last: string): Unnumbered[] {
  const applied = job.commands.findLast((command) => command.applied_at !== null && command.applied_at_step !== null);
  const from = Date.parse(job.created_at);
  const each = applied ? (Date.parse(applied.applied_at!) - from) / applied.applied_at_step! : 4 * 60_000;
  const steps = Math.min(200, Math.floor((Date.parse(last) - from) / Math.max(each, 60_000)));
  return Array.from({ length: steps }, (_, index) => ({
    job_id: job.id,
    type: "step.started",
    actor: "agent",
    at: new Date(from + each * (index + 1) - 1).toISOString(),
    data: { step: index + 1 },
  }));
}

function after(moment: string, minutes: number): string {
  return new Date(Date.parse(moment) + minutes * 60_000).toISOString();
}

/** One settled call for each purpose the job spent money on, and one still open. */
export function spendOf(job: JobDetail): SpendEntry[] {
  const entry = (purpose: SpendPurpose, index: number): SpendEntry => ({
    id: `sp_${index}`,
    purpose,
    model: WRITER,
    strand_id: null,
    reserved_usd: "0.12",
    actual_usd: job.spend.by_purpose[purpose] ?? null,
    basis: "reported",
    input_tokens: 21_400,
    cached_tokens: 12_800,
    output_tokens: 960,
    provider: "",
    settled: true,
    at: after(job.created_at, index * 7),
  });
  const settled = (Object.keys(job.spend.by_purpose) as SpendPurpose[]).map(entry);
  const open = Number(job.spend.reserved_usd) > 0;
  return open ? [...settled, { ...entry("work", settled.length), actual_usd: null, reserved_usd: job.spend.reserved_usd, settled: false }] : settled;
}
