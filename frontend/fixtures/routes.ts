import { readFileSync } from "node:fs";
import { join } from "node:path";
import type {
  Ask,
  AskAnswer,
  Digest,
  RoundCreate,
  Kept,
  KeptRevert,
  KeptVersion,
  KeptWrite,
  SuggestionAnswer,
  Action,
  ActionDecision,
  CheckWaiver,
  ClauseEdit,
  Command,
  CommandCreate,
  CommandEdit,
  ConnectionToolEdit,
  ConnectionWrite,
  Deliverable,
  GatewayWrite,
  JobCreate,
  ImportanceChange,
  LimitsInput,
  MaterialChange,
  MaterialIn,
  JobPeople,
  ModelChange,
  ModelEdit,
  PersonWrite,
  PromptActivate,
  QuestionAnswer,
  SettingsInput,
  StandingWork,
  StandingWrite,
  VerdictCreate,
  PassageLock,
  VersionCreate,
  VersionDiff,
} from "../src/api/contract.ts";
import { cellName } from "../src/lib/cells.ts";
import { compareTexts } from "../src/lib/diff.ts";
import type { JobFixture } from "./build.ts";
import { card, clause, command as newCommand, content, defaultLimits, hash, job as newJob, jobRound, ME, spend, unsetLimits, version } from "./build.ts";
import { at } from "./clock.ts";
import { addTo, boardLook, changeIn, kept, peekAt, takeIn } from "./material.ts";
import { traceOf } from "./history.ts";
import { newTrial } from "./learning.ts";
import { pagePicture, photograph, site } from "./pages.ts";
import { addGateway, namedModel, tryGateway, tryModel } from "./gateways.ts";
import { changeCommand, openRound, roundOf } from "./rounds.ts";
import { recognise } from "./recognise.ts";
import { Refusal } from "./refusal.ts";
import { newTools, presets, session } from "./setup.ts";
import { whyOf } from "./why.ts";
import type { World } from "./world.ts";
import { deskIn } from "./world.ts";

/** What the server puts into a page before it is shown, so that a person can point at a part of it. */
const preview = readFileSync(join(import.meta.dirname, "../../backend/dobby/deliverables/preview.js"), "utf8");

// Answers for every route of the API. A request that changes something changes the world it was
// given, simply: enough to see a view react, not enough to test the server's rules.

/** Something that is not JSON: a picture, a page or a file. */
export interface Raw {
  raw: string;
  type: string;
  headers?: Record<string, string>;
}

export interface Request {
  world: World;
  params: Record<string, string>;
  query: URLSearchParams;
  body: unknown;
  /** The moment it is in the story. */
  now: string;
  /** Tells every open page that something happened. */
  tell: (type: string, job: string | null, data?: Record<string, unknown>) => void;
  /** Does something a little later, as a worker would. */
  later: (milliseconds: number, act: () => void) => void;
}

type Answer = (request: Request) => unknown;

function found<T>(item: T | undefined, what: string): T {
  if (item === undefined) throw new Refusal(404, "not_found", `This ${what} does not exist, or was deleted.`);
  return item;
}

const jobIn = ({ world, params }: Request): JobFixture => found(world.jobs.find((each) => each.detail.id === params["job"]), "job");

function byId<T extends { id: string }>(items: readonly T[], id: string | undefined, what: string): T {
  return found(items.find((each) => each.id === id), what);
}

function removeById(items: { id: string }[], id: string | undefined, what: string): void {
  items.splice(items.indexOf(byId(items, id, what)), 1);
}

let count = 0;
const newId = (prefix: string) => `${prefix}_new${(count += 1)}`;

const contentIn = (request: Request) =>
  found(
    jobIn(request).contents.find(
      (each) => each.deliverable_id === request.params["deliverable"] && each.version === Number(request.params["version"]),
    ),
    "version",
  );

/** As the server sends it: the words in an office file are for comparing, and nobody reads them as a text. */
const sentContent = (request: Request) => {
  const written = contentIn(request);
  const { media_type } = found(jobIn(request).detail.deliverables.find(({ id }) => id === written.deliverable_id), "file");
  return { ...written, media_type, ...(/officedocument|pdf/.test(media_type) && { text: null, marks: [] }) };
};

function reopen(fixture: JobFixture): void {
  const { detail } = fixture;
  detail.needs = [...detail.questions.filter((each) => each.answer === null), ...detail.actions.filter((each) => each.status === "proposed" || each.status === "unknown")].length;
  if (detail.needs === 0 && detail.status === "waiting") Object.assign(detail, { status: "running", activity: "Carrying on with your answer." });
}

/** Words that differ. The server compares sentence by sentence first, and then the words in them. */
function diff(deliverable: string, before: { version: number; text: string | null }, after: { version: number; text: string | null }): VersionDiff {
  const parts = compareTexts(before.text ?? "", after.text ?? "").map((stretch) => ({
    kind: stretch.changed ? "changed" : "same",
    before: stretch.before,
    after: stretch.after,
  }));
  return { deliverable_id: deliverable, before: before.version, after: after.version, parts, note: "" };
}

/** A workbook is compared by its cells, "Costs!B4: 104", as the server does it. */
const wordsOf = (written: JobFixture["contents"][number] | undefined): string =>
  written?.text ?? written?.sheet.flatMap(({ name, rows }) => rows.flatMap((row, line) => row.flatMap((cell, column) => (cell ? `${name}!${cellName(line, column)}: ${cell}` : [])))).join("\n") ?? "";

const statusAfter: Partial<Record<CommandCreate["kind"], [JobFixture["detail"]["status"], string]>> = {
  pause: ["paused", `Paused by ${ME}.`],
  resume: ["running", "Carrying on."],
  cancel: ["cancelled", ""],
  finish: ["running", "Checking what exists, to finish."],
  revise: ["running", "Reading what you asked for."],
};

/** A question is known by what it asks and offers, so one that has changed since is not there any more. */
function askIn(request: Request): { ask: Ask; digest: Digest } {
  const digest = jobIn(request).detail.outcome?.digest;
  const ask = digest?.asks.find(({ id }) => id === request.params["ask"]);
  if (!digest || !ask || ask.given?.command_id) throw new Refusal(409, "conflict", "What is open has changed. Reload the page.");
  return { ask, digest };
}

const isOpen = ({ answers, given: said }: Ask) => said === null || said.answer === null || answers[said.answer]?.act !== "settle";

/** A result is complete once nobody has anything left to do about it. */
function settle(detail: JobFixture["detail"], digest: Digest): void {
  if (digest.asks.length + digest.still_to_do.length === 0 && detail.outcome?.gaps.length) return; // it has no digest
  const status = digest.still_to_do.length > 0 || digest.asks.some(isOpen) ? "partial" : "complete";
  Object.assign(detail, { status, needs: digest.asks.filter((ask) => ask.given === null).length });
  if (detail.outcome) detail.outcome.status = status;
}

function sendCommand(request: Request): Command {
  const { body, now, tell, later } = request;
  const { detail } = jobIn(request);
  const wanted = body as CommandCreate;
  const command = newCommand(newId("cmd"), wanted.text ?? "", {
    number: detail.commands.length + 1,
    round: detail.round,
    kind: wanted.kind,
    timing: wanted.timing ?? "after_step",
    clause_id: wanted.clause_id ?? null,
    deliverable_id: wanted.deliverable_id ?? null,
    passage: wanted.passage ?? "",
    strand_id: wanted.strand_id ?? null,
    status: "received",
    at: now,
    applied_at: null,
    applied_at_step: null,
  });
  command.materials = addTo(detail, wanted.materials ?? [], now, command.id);
  detail.commands.push(command);
  if (wanted.kind === "revise" && detail.finished_at) openRound(detail, command, wanted, now);
  tell("command.received", detail.id);
  later(wanted.timing === "now" ? 400 : 2_500, () => {
    Object.assign(command, { status: "applied", applied_at: now, applied_at_step: 47 });
    const [status, activity] = statusAfter[wanted.kind] ?? [];
    if (status === "cancelled") detail.finished_at = now;
    const reader = detail.strands.find((each) => each.id === command.strand_id);
    if (reader) command.read_by = [{ strand_id: reader.id, name: reader.title, step: reader.steps + 1 }];
    if (status) Object.assign(detail, { status, activity, headline: status === "cancelled" ? "Stopped by you." : detail.headline });
    tell("command.applied", detail.id);
  });
  return structuredClone(command);
}

function createJob({ world, body, now, tell }: Request): JobFixture["detail"] {
  const wanted = body as JobCreate;
  const lines = wanted.request.split("\n").map((line) => line.trim()).filter(Boolean);
  const detail = newJob({
    id: newId("job"),
    title: lines[0]!.slice(0, 70),
    request: wanted.request,
    status: "running",
    phase: "triage",
    activity: "Reading your brief.",
    created_at: now,
    updated_at: now,
    spend: spend("0", "0.05", String(wanted.limits?.budget_usd ?? defaultLimits.budget_usd), { calls: 0 }),
    brief: { version: 1, purpose: "", audience: "You", success: "", clauses: lines.map((line, index) => clause(index + 1, line)) },
  });
  addTo(detail, wanted.materials ?? [], now, null);
  world.jobs.unshift({ detail, contents: [] });
  tell("job.created", detail.id);
  return detail;
}

function decide(request: Request): Action {
  const fixture = jobIn(request);
  const wanted = request.body as ActionDecision;
  const action = byId(fixture.detail.actions, request.params["action"], "action");
  const newer = fixture.overtakes?.[action.id];
  if (newer && action.status === "proposed") {
    Object.assign(action, { status: "voided", receipt: "A new version replaced it." });
    fixture.detail.actions.push(newer);
    request.tell("action.proposed", fixture.detail.id);
  }
  if (action.fingerprint !== wanted.fingerprint || action.status !== "proposed") {
    throw new Refusal(409, "conflict", "A newer version took the place of this one. Read that one and decide on it.");
  }
  action.status = wanted.approve ? "approved" : "denied";
  action.decided_by = ME;
  action.decided_at = request.now;
  action.guidance = wanted.guidance ?? "";
  reopen(fixture);
  request.tell("action.decided", fixture.detail.id);
  if (wanted.approve) {
    request.later(2_000, () => {
      action.status = "confirmed";
      action.receipt = "Accepted by mail.caldervalley.example.";
      request.tell("action.finished", fixture.detail.id);
    });
  }
  return action;
}

function saveVersion(request: Request): Deliverable {
  const { detail, contents } = jobIn(request);
  const wanted = request.body as VersionCreate;
  const deliverable = byId(detail.deliverables, request.params["deliverable"], "deliverable");
  if (wanted.base_version !== deliverable.current_version) {
    throw new Refusal(409, "conflict", "A newer version was saved while you were writing. Your text is still here.");
  }
  const number = deliverable.current_version + 1;
  deliverable.versions.push({ ...version(number, "10:40", { author: ME, note: wanted.note ?? "" }), created_at: request.now });
  deliverable.current_version = number;
  contents.push(content(deliverable.id, number, wanted.text));
  request.tell("deliverable.version", detail.id, { deliverable_id: deliverable.id, version: number });
  return deliverable;
}

const standingFrom = (wanted: StandingWrite, id: string, now: string): StandingWork => ({
  model: null,
  notify: "on_change",
  recipients: [],
  run_if_missed: true,
  ends_at: null,
  max_runs: null,
  answers: [],
  ...wanted,
  id,
  trigger: {
    cron: "",
    timezone: "Europe/London",
    at: null,
    url: "",
    every_minutes: 60,
    ...wanted.trigger,
    hook_path: wanted.trigger.kind === "webhook" ? `/api/hooks/${hash(id).slice(0, 24)}` : "",
  },
  limits: { ...unsetLimits, ...(wanted.limits as object) },
  runs: 0,
  active: wanted.active ?? true,
  end_reason: "",
  next_run_at: wanted.trigger.kind === "once" ? (wanted.trigger.at ?? null) : wanted.trigger.kind === "cron" ? at("2026-12-31 09:00") : null,
  last_run_at: null,
  last_job_id: null,
  last_change: "",
  created_at: now,
});

function keepAnOwner(world: World, leaving: string | undefined, role: string | undefined): void {
  if (role !== "owner" && !world.people.some((each) => each.role === "owner" && each.id !== leaving)) {
    throw new Refusal(409, "conflict", "Somebody has to be the owner. Make another person an owner first.");
  }
}

export const routes: Record<string, Answer> = {
  "GET /health": ({ world }) => ({ status: "ok", version: world.system.version, database: true }),

  "GET /session": ({ world }) => world.session,
  "POST /session": ({ world, body }) => {
    const { name, passcode } = body as { name: string; passcode: string };
    if (passcode !== "let me in") throw new Refusal(401, "sign_in_required", "This name and passcode do not match.");
    const person = world.people.find((each) => each.name === name) ?? session.person;
    return (world.session = { person, needs_sign_in: false });
  },
  "DELETE /session": ({ world }) => void (world.session = { person: null, needs_sign_in: true }),

  "GET /desk": ({ world }) => deskIn(world),
  "POST /desk/seen": ({ world }) => {
    world.seen = true;
    return deskIn(world);
  },

  "GET /jobs": ({ world, query }) => {
    const statuses = query.getAll("status");
    const words = (query.get("q") ?? "").toLowerCase();
    const matching = world.jobs
      .map(({ detail }) => card(detail))
      .filter((each) => statuses.length === 0 || statuses.includes(each.status))
      .filter((each) => `${each.title} ${each.request} ${each.headline}`.toLowerCase().includes(words))
      .filter((each) => !query.get("standing") || each.standing_id === query.get("standing"))
      .toSorted((a, b) => b.created_at.localeCompare(a.created_at));
    const from = matching.findIndex((each) => each.id === query.get("before")) + 1;
    return matching.slice(from, from + Number(query.get("limit") ?? 50));
  },
  "POST /jobs": createJob,
  "GET /jobs/:job": (request) => jobIn(request).detail,
  "DELETE /jobs/:job": (request) => {
    request.world.jobs.splice(request.world.jobs.indexOf(jobIn(request)), 1);
    request.tell("job.deleted", null, { job_id: request.params["job"] });
  },
  "GET /jobs/:job/trace": (request) => {
    const after = Number(request.query.get("after") ?? 0);
    return traceOf(jobIn(request).detail)
      .filter((each) => each.seq > after)
      .slice(0, Number(request.query.get("limit") ?? 500));
  },
  "POST /jobs/:job/asks/:ask/answer": (request) => {
    const { detail } = jobIn(request);
    const { ask, digest } = askIn(request);
    const { answer = null, words = "", materials = [] } = request.body as AskAnswer;
    if (ask.given && (ask.given.answer !== answer || ask.given.words !== words)) throw new Refusal(409, "conflict", `${ask.given.by} has answered this already.`);
    const letters = addTo(detail, materials, request.now, null);
    ask.given = { answer, words, files: detail.materials.filter(({ letter }) => letters.includes(letter)).map(({ name }) => name), by: ME, at: request.now, command_id: null };
    settle(detail, digest);
    request.tell("ask.answered", detail.id);
    return detail;
  },
  "DELETE /jobs/:job/asks/:ask/answer": (request) => {
    const { detail } = jobIn(request);
    const { ask, digest } = askIn(request);
    ask.given = null;
    settle(detail, digest);
    request.tell("ask.answered", detail.id);
    return detail;
  },
  "POST /jobs/:job/changes": (request) => {
    const { detail } = jobIn(request);
    const digest = detail.outcome?.digest;
    const { limits } = request.body as RoundCreate;
    if (!digest) throw new Refusal(409, "conflict", "Dobby is at work on this already.");
    const command = newCommand(newId("cmd"), "Do what was decided, and what is still to do.", { number: detail.commands.length + 1, round: detail.round, kind: "revise", status: "applied", at: request.now });
    for (const ask of digest.asks) if (ask.given) ask.given.command_id = command.id;
    detail.rounds = detail.rounds.length > 0 ? detail.rounds : [jobRound(1, detail.created_at, { opened_at: detail.created_at })];
    Object.assign(detail.rounds.at(-1)!, {
      status: "done",
      closed_at: request.now,
      outcome: detail.outcome,
      checks: detail.checks,
      spent_usd: detail.spend.spent_usd,
      files: detail.deliverables.map((each) => ({ deliverable_id: each.id, title: each.title, before: null, after: each.current_version, changed: 0, of: 0, first: [] })),
    });
    detail.commands.push(command);
    openRound(detail, command, { kind: "revise", ...(limits && { limits }) }, request.now);
    Object.assign(detail, { status: "running", activity: "Doing what was decided." });
    request.tell("command.received", detail.id);
    return command;
  },
  "POST /jobs/:job/commands": sendCommand,
  "PATCH /jobs/:job/commands/:command": (request) => {
    const { detail } = jobIn(request);
    const { command, event } = changeCommand(detail, request.params["command"], request.body as CommandEdit);
    request.tell(event, detail.id);
    return command;
  },
  "GET /jobs/:job/rounds/:number": (request) => roundOf(jobIn(request).detail, Number(request.params["number"])),
  "POST /jobs/:job/strands/:strand/stop": (request) => {
    const { detail } = jobIn(request);
    const strand = byId(detail.strands, request.params["strand"], "assistant");
    Object.assign(strand, { status: "stopped", result: `Stopped by ${ME}. It had read 1 source.` });
    request.tell("strand.finished", detail.id);
    return strand;
  },
  "POST /jobs/:job/clauses": (request) => {
    const { brief, id } = jobIn(request).detail;
    const { text } = request.body as ClauseEdit;
    const number = brief.clauses.length + 1;
    brief.clauses.push({ ...clause(number, text ?? ""), id: newId("cl") });
    brief.version += 1;
    request.tell("brief.changed", id);
    return brief;
  },
  "PATCH /jobs/:job/clauses/:clause": (request) => {
    const { brief, id } = jobIn(request).detail;
    const { confirm, unchanged_by: left, ...edit } = request.body as ClauseEdit;
    const target = byId(brief.clauses, request.params["clause"], "clause");
    Object.assign(target, given(edit), edit.text ? { origin: "written" } : confirm ? { origin: "confirmed" } : {});
    target.changed_by = edit.text ? [] : target.changed_by.filter((each) => each.command_id !== left);
    brief.version += 1;
    request.tell("brief.changed", id);
    return brief;
  },
  "POST /jobs/:job/materials": (request) => {
    const { detail } = jobIn(request);
    if (detail.finished_at) throw new Refusal(409, "conflict", "This job has ended. Add it with a revision.");
    const letters = addTo(detail, request.body as MaterialIn[], request.now, null);
    request.tell("material.added", detail.id, { letters });
    return detail.materials.filter(({ letter }) => letters.includes(letter));
  },
  "PATCH /jobs/:job/materials/:letter": (request) => {
    const { detail } = jobIn(request);
    const item = changeIn(detail, request.params["letter"] ?? "", request.body as MaterialChange);
    request.tell("material.changed", detail.id, { letter: item.letter });
    return item;
  },
  "PATCH /jobs/:job/choices/:choice": (request) => {
    const { detail, weighed } = jobIn(request);
    const choice = byId(detail.choices, request.params["choice"], "choice");
    const { criterion, importance } = request.body as ImportanceChange;
    const others = choice.criteria.filter((each) => each.name !== criterion);
    if (others.every((each) => each.importance === "none") && importance === "none") throw new Refusal(422, "invalid", "Something has to count, or nothing can come first.");
    const criteria = choice.criteria.map((each) => (each.name === criterion ? { ...each, importance, set_by: ME } : each));
    Object.assign(choice, weighed?.[`${criterion} ${importance}`], { criteria });
    request.tell("choice.changed", detail.id, { id: choice.id, criterion, importance });
    return choice;
  },
  "GET /jobs/:job/choices/:choice/workbook": (request): Raw => {
    byId(jobIn(request).detail.choices, request.params["choice"], "choice");
    return { raw: "", type: "application/octet-stream", headers: { "content-disposition": 'attachment; filename="Which flat.xlsx"' } };
  },
  "PATCH /jobs/:job/limits": (request) => {
    const { detail } = jobIn(request);
    for (const [field, value] of Object.entries(request.body as LimitsInput)) {
      const cleared = value === null || value === "";
      if (field === "permissions") Object.assign(detail.limits.permissions, value);
      else Object.assign(detail.limits, { [field]: cleared ? defaultLimits[field as keyof typeof defaultLimits] : value });
      const layer = detail.limits.sources.find((source) => source.field === field);
      if (layer) layer.layer = cleared ? "default" : "job";
    }
    detail.limit_usd = detail.spend.limit_usd = detail.limits.budget_usd;
    detail.time.working_limit_seconds = detail.limits.working_minutes === null ? null : detail.limits.working_minutes * 60;
    detail.deadline_at = detail.time.deadline_at = detail.limits.deadline_at;
    request.tell("limits.changed", detail.id);
    return detail.limits;
  },
  "PATCH /jobs/:job/model": (request) => {
    const { detail } = jobIn(request);
    const wanted = request.body as ModelChange;
    if (wanted.model) detail.model = wanted.model;
    if (wanted.review_model) detail.review_model = wanted.review_model;
    request.tell("model.changed", detail.id);
    return detail;
  },
  "POST /jobs/:job/questions/:question/answer": (request) => {
    const fixture = jobIn(request);
    const question = byId(fixture.detail.questions, request.params["question"], "question");
    const wanted = request.body as QuestionAnswer;
    Object.assign(question, { answer: wanted.answer, answered_at: request.now, agreed: wanted.answer === question.assumption });
    addTo(fixture.detail, wanted.materials ?? [], request.now, null);
    reopen(fixture);
    request.tell("question.answered", fixture.detail.id);
    return question;
  },
  "POST /jobs/:job/actions/:action/decision": decide,
  "POST /jobs/:job/actions/:action/resolve": (request) => {
    const fixture = jobIn(request);
    const wanted = request.body as { happened: boolean; note?: string };
    const action = byId(fixture.detail.actions, request.params["action"], "action");
    action.status = wanted.happened ? "confirmed" : "failed";
    action.receipt = wanted.note || `${ME} looked, and said so.`;
    const digest = fixture.detail.outcome?.digest;
    if (digest) {
      digest.asks = digest.asks.filter(({ covers }) => !covers.includes(`action:${action.id}`));
      settle(fixture.detail, digest);
    }
    reopen(fixture);
    request.tell("action.finished", fixture.detail.id);
    return action;
  },
  "POST /jobs/:job/checks/:check/waive": (request) => {
    const { detail } = jobIn(request);
    const { reason, also = [] } = request.body as CheckWaiver;
    const check = byId(detail.checks, request.params["check"], "check");
    for (const each of [check, ...also.map((id) => byId(detail.checks, id, "check"))]) {
      Object.assign(each, { status: "waived", waived_by: ME, waived_reason: reason });
    }
    const digest = detail.outcome?.digest;
    if (digest) {
      const isLeft = (cover: string) => detail.checks.some(({ id, status }) => `check:${id}` === cover && status === "waived");
      digest.still_to_do = digest.still_to_do.filter(({ covers }) => !covers.some(isLeft));
      settle(detail, digest);
    }
    request.tell("check.finished", detail.id);
    return check;
  },
  "POST /jobs/:job/checks/:check/rerun": (request) => {
    const { detail } = jobIn(request);
    const check = byId(detail.checks, request.params["check"], "check");
    Object.assign(check, { status: "running" });
    request.tell("check.started", detail.id);
    return check;
  },
  "PUT /jobs/:job/people": (request) => {
    const { detail } = jobIn(request);
    const { viewers, approvers } = request.body as JobPeople;
    const named = (ids: readonly string[]) => request.world.people.filter((each) => ids.includes(each.id)).map((each) => each.name);
    Object.assign(detail, { viewers: named(viewers), approvers: named(approvers) });
    request.tell("limits.changed", detail.id);
    return detail;
  },
  "PUT /jobs/:job/verdict": (request) => {
    const { detail } = jobIn(request);
    detail.verdict = { note: "", ...(request.body as VerdictCreate), by: ME, at: request.now };
    return detail.verdict;
  },
  "GET /jobs/:job/sources/:source": (request) => {
    const { detail, sourceTexts } = jobIn(request);
    const source = byId(detail.sources, request.params["source"], "source");
    const quoted = detail.claims
      .flatMap((claim) => claim.evidence)
      .filter((each) => each.source_id === source.id)
      .map((each) => `${each.locator}\n${each.before}${each.quote}${each.after}`);
    return { source, text: sourceTexts?.[source.id] ?? [source.title, ...quoted].join("\n\n") };
  },

  "GET /jobs/:job/deliverables/:deliverable/versions/:version": sentContent,
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/diff": (request) => {
    const after = contentIn(request);
    const wanted = Number(request.query.get("before") ?? after.version - 1);
    const before = jobIn(request).contents.find((each) => each.deliverable_id === after.deliverable_id && each.version === wanted);
    return diff(after.deliverable_id, { version: before?.version ?? 0, text: wordsOf(before) }, { version: after.version, text: wordsOf(after) });
  },
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/pages/:page": (request): Raw => {
    const { deliverable = "", version: number, page } = request.params;
    const picture = pagePicture(jobIn(request), deliverable, Number(number), Number(page));
    return { raw: found(picture ?? undefined, "page"), type: "image/svg+xml" };
  },
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/pictures/*": (): Raw => ({ raw: photograph, type: "image/svg+xml" }),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/changes": (request) => found(jobIn(request).changes?.[request.params["deliverable"] ?? ""], "comparison"),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/changes.patch": (request): Raw => ({
    raw: found(jobIn(request).changes?.[request.params["deliverable"] ?? ""], "comparison")
      .files.flatMap(({ path, lines }) => [`--- a/${path}`, `+++ b/${path}`, ...lines.map(({ kind, text }) => `${{ same: " ", added: "+", removed: "-" }[kind]}${text}`)])
      .join("\n"),
    type: "text/x-patch",
    headers: { "content-disposition": 'attachment; filename="changes.patch"' },
  }),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/files": (request) =>
    Object.entries(found(jobIn(request).projects?.[request.params["deliverable"] ?? ""], "project")).map(([path, text]) => ({ path, size_bytes: text?.length ?? 1_840_000 })),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/files/*": (request) => {
    const path = request.params["*"] ?? "";
    const project = found(jobIn(request).projects?.[request.params["deliverable"] ?? ""], "project");
    if (!(path in project)) throw new Refusal(404, "not_found", "There is no such file.");
    const text = project[path] ?? null;
    return { path, text, size_bytes: text?.length ?? 1_840_000 };
  },
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/content-block": (request) => found(jobIn(request).questions?.[request.params["deliverable"] ?? ""], "page"),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/links": (request) =>
    Object.values(jobIn(request).sites?.[request.params["deliverable"] ?? ""] ?? {}).flatMap(({ body }) => Array.from(body.matchAll(/<a href="((?:https|tel|mailto):[^"]*)"/g), ([, address]) => address)),
  "GET /jobs/:job/why/:ref": (request) => whyOf(jobIn(request).detail, request.params["ref"] ?? ""),
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/site/*": (request): Raw => {
    const { params } = request;
    const { sites, projects } = jobIn(request);
    const id = params["deliverable"] ?? "";
    const part = found((sites?.[id] ?? (projects?.[id] ? {} : site))[params["*"] || "index.html"], "file");
    return {
      raw: part.type === "text/html" ? part.body.replace(/^(?:\s*<!doctype[^>]*>)?/i, (start) => `${start}<script>${preview}</script>`) : part.body,
      type: part.type,
      // The site is a stranger: its own origin, no network, and only our pages may frame it.
      headers: { "content-security-policy": "sandbox allow-scripts allow-forms; default-src 'self' 'unsafe-inline' data:; frame-ancestors 'self'" },
    };
  },
  "GET /jobs/:job/deliverables/:deliverable/versions/:version/download": (request): Raw => {
    const deliverable = byId(jobIn(request).detail.deliverables, request.params["deliverable"], "deliverable");
    const name = deliverable.filename.replace(/[^.]+$/, request.query.get("format") || "$&");
    // A picture shows the file itself. The ones here are all drawn in words.
    if (deliverable.media_type.startsWith("image/")) {
      const drawn = contentIn(request).text ?? jobIn(request).pictures?.[deliverable.id] ?? photograph;
      return { raw: drawn, type: "image/svg+xml", headers: { "content-disposition": `attachment; filename="${name}"` } };
    }
    return { raw: contentIn(request).text ?? "", type: "application/octet-stream", headers: { "content-disposition": `attachment; filename="${name}"` } };
  },
  "POST /jobs/:job/deliverables/:deliverable/versions": saveVersion,
  "POST /jobs/:job/deliverables/:deliverable/locks": (request) => {
    const { detail } = jobIn(request);
    const deliverable = byId(detail.deliverables, request.params["deliverable"], "deliverable");
    deliverable.locked.push({ id: newId("lck"), text: (request.body as PassageLock).text, reason: "", removed: false });
    request.tell("deliverable.passages", detail.id, { deliverable_id: deliverable.id });
    return deliverable;
  },
  "DELETE /jobs/:job/deliverables/:deliverable/locks/:lock": (request) => {
    const deliverable = byId(jobIn(request).detail.deliverables, request.params["deliverable"], "deliverable");
    removeById(deliverable.locked, request.params["lock"], "passage");
    return deliverable;
  },

  "PUT /files": ({ query, body, now }) => takeIn(newId("file"), query.get("name") ?? "file", query.get("how") ?? "uploaded", (body as Buffer | undefined) ?? Buffer.alloc(0), now),
  "POST /files/from-result": ({ world, body, now }) => {
    const wanted = body as { job_id: string; deliverable_id: string; version: number };
    const { detail, contents } = found(world.jobs.find((each) => each.detail.id === wanted.job_id), "job");
    const deliverable = byId(detail.deliverables, wanted.deliverable_id, "deliverable");
    const text = contents.find((each) => each.deliverable_id === deliverable.id && each.version === wanted.version)?.text ?? "";
    const taken = takeIn(newId("file"), deliverable.filename, "result", Buffer.from(text), now);
    taken.origin = { how: "result", job_id: detail.id, job_title: detail.title, deliverable_id: deliverable.id, version: wanted.version, partial: detail.status !== "complete" };
    return taken;
  },
  "GET /files/:id/peek": ({ world, params }) => peekAt(params["id"] ?? "", world.jobs.map(({ detail }) => detail)),
  "GET /files/:id/look": () => boardLook,
  "GET /files/:id": ({ world, params }) => byId(world.jobs.flatMap(({ detail }) => detail.files), params["id"], "file"),
  "GET /files/:id/content": ({ params }): Raw => {
    const { type, body } = kept(params["id"] ?? "");
    return type.startsWith("image/") ? { raw: photograph, type: "image/svg+xml" } : { raw: body, type };
  },
  "DELETE /files/:id": () => undefined,

  "GET /standing": ({ world }) => world.standing,
  "POST /standing": ({ world, body, now, tell }) => {
    const work = standingFrom(body as StandingWrite, newId("sw"), now);
    world.standing.push(work);
    tell("standing.changed", null);
    return work;
  },
  "PUT /standing/:id": ({ world, params, body, now, tell }) => {
    const work = byId(world.standing, params["id"], "standing work");
    const wanted = body as StandingWrite;
    Object.assign(work, standingFrom(wanted, work.id, now), {
      runs: work.runs,
      last_run_at: work.last_run_at,
      last_job_id: work.last_job_id,
      last_change: work.last_change,
      created_at: work.created_at,
      end_reason: wanted.active === false ? "Paused by a person." : "",
      answers: work.answers,
    });
    tell("standing.changed", null);
    return work;
  },
  "DELETE /standing/:id": ({ world, params }) => removeById(world.standing, params["id"], "standing work"),
  "DELETE /standing/:id/answers": ({ world, params, query, tell }) => {
    const work = byId(world.standing, params["id"], "standing work");
    const place = work.answers.findIndex((each) => each.question === query.get("question"));
    if (place < 0) throw new Refusal(404, "not_found", "This answer is no longer here.");
    work.answers.splice(place, 1);
    tell("standing.changed", null);
    return work;
  },
  "POST /standing/:id/run": ({ world, params, now, tell }) => {
    const work = byId(world.standing, params["id"], "standing work");
    const job = createJob({ world, body: { request: work.request }, now, tell } as Request);
    Object.assign(job, { title: work.title, standing_id: work.id });
    Object.assign(work, { last_run_at: now, last_job_id: job.id, last_change: "", runs: work.runs + 1 });
    tell("standing.changed", null);
    return work;
  },

  "GET /gateways/presets": () => presets,
  "POST /gateways/recognise": ({ body }) => recognise((body as { text: string }).text),
  "GET /gateways": ({ world }) => world.gateways,
  "POST /gateways": ({ world, body, now, tell }) => {
    const gateway = addGateway(world, body as GatewayWrite, newId("gw"), now);
    tell("gateway.changed", null);
    return gateway;
  },
  "PUT /gateways/:id": ({ world, params, body, now }) => tryGateway(world, byId(world.gateways, params["id"], "gateway"), body as GatewayWrite, now),
  "DELETE /gateways/:id": ({ world, params }) => removeById(world.gateways, params["id"], "gateway"),
  "POST /gateways/:id/refresh": ({ world, params, now }) => Object.assign(byId(world.gateways, params["id"], "gateway"), { refreshed_at: now }),

  "GET /models": ({ world, query }) => {
    const words = (query.get("q") ?? "").toLowerCase();
    const gateway = query.get("gateway");
    return world.models.filter((each) => `${each.name} ${each.ref}`.toLowerCase().includes(words) && (!gateway || each.gateway_id === gateway));
  },
  "PATCH /models": ({ world, query, body }) => {
    const model = namedModel(world, query.get("ref") ?? "");
    const edit = body as ModelEdit;
    // Null takes back what a person entered, and the fixtures remember nothing else about a price.
    const price = edit.input_usd_per_million === undefined ? {} : { price_provenance: edit.input_usd_per_million === null ? "unknown" : "person" };
    const pages = edit.makes_pages === undefined ? {} : { makes_pages_provenance: "person" };
    return Object.assign(model, edit, price, pages);
  },
  "POST /models/probe": ({ world, query, now }) => tryModel(found(world.models.find((each) => each.ref === query.get("ref")), "model"), now),

  "GET /settings": ({ world }) => world.settings,
  "PUT /settings": ({ world, body, tell }) => {
    const wanted = body as SettingsInput;
    Object.assign(world.settings, given(wanted));
    tell("settings.changed", null);
    return world.settings;
  },

  "GET /people": ({ world }) => world.people,
  "POST /people": ({ world, body, now }) => {
    const { passcode, ...wanted } = body as PersonWrite;
    if (world.people.some((each) => each.name === wanted.name)) throw new Refusal(409, "conflict", `There is already somebody called ${wanted.name}.`);
    const person = { ...wanted, id: newId("pe"), has_passcode: Boolean(passcode), created_at: now };
    world.people.push(person);
    return person;
  },
  "PUT /people/:id": ({ world, params, body }) => {
    const { passcode, ...wanted } = body as PersonWrite;
    keepAnOwner(world, params["id"], wanted.role);
    return Object.assign(byId(world.people, params["id"], "person"), given(wanted), passcode ? { has_passcode: true } : {});
  },
  "DELETE /people/:id": ({ world, params }) => {
    keepAnOwner(world, params["id"], undefined);
    removeById(world.people, params["id"], "person");
  },

  "GET /connections": ({ world }) => world.connections,
  "POST /connections": ({ world, body }) => {
    const { name, url } = body as ConnectionWrite;
    const connection = { id: newId("co"), name, url, status: "ok" as const, status_detail: "", tools: structuredClone(newTools) };
    world.connections.push(connection);
    return connection;
  },
  "DELETE /connections/:id": ({ world, params }) => removeById(world.connections, params["id"], "connection"),
  "POST /connections/:id/refresh": ({ world, params }) => byId(world.connections, params["id"], "connection"),
  "PATCH /connections/:id/tools/:name": ({ world, params, body }) => {
    const connection = byId(world.connections, params["id"], "connection");
    const tool = found(connection.tools.find((each) => each.name === params["name"]), "tool");
    const { definition_hash: _, ...edit } = body as ConnectionToolEdit;
    Object.assign(tool, given(edit), edit.accepted ? { changed: false, changes: [] } : {});
    return connection;
  },

  "GET /kept": ({ world }) => world.kept,
  "POST /kept": ({ world, body, now }) => {
    const { text, about = "result", kinds = [], job_id = null } = body as KeptWrite;
    refuseKey(text);
    const from = world.jobs.find(({ detail }) => detail.id === job_id)?.detail;
    return keep(world, { text, about, kinds, job_id: from?.id ?? null, job_title: from?.title ?? "" }, now);
  },
  "PUT /kept/:id": ({ world, params, body, now }) => {
    const { text, about = "result", kinds = [] } = body as KeptWrite;
    refuseKey(text);
    return reword(world, byId(world.kept, params["id"], "sentence"), { text, about, kinds }, now);
  },
  "DELETE /kept/:id": ({ world, params }) => removeById(world.kept, params["id"], "sentence"),
  "GET /kept/:id/versions": ({ world, params }) => {
    const sentence = byId(world.kept, params["id"], "sentence");
    return world.keptVersions[sentence.id] ?? [asVersion(sentence, sentence.created_at)];
  },
  "POST /kept/:id/revert": ({ world, params, body, now }) => {
    const sentence = byId(world.kept, params["id"], "sentence");
    const { text, about, kinds } = found(world.keptVersions[sentence.id]?.find((each) => each.version === (body as KeptRevert).version), "version");
    return reword(world, sentence, { text, about, kinds }, now);
  },
  "POST /kept/:id/offer": ({ world, params, now }) => {
    const sentence = byId(world.kept, params["id"], "sentence");
    return Object.assign(sentence, { offered: true, trial: sentence.trial?.status === "done" ? sentence.trial : newTrial(sentence.id, now) });
  },
  "DELETE /kept/:id/offer": ({ world, params }) => {
    const sentence = byId(world.kept, params["id"], "sentence");
    if (sentence.yours) sentence.offered = false;
    else removeById(world.kept, sentence.id, "sentence"); // it goes on being its person's, whose list this is not
  },
  "POST /kept/:id/share": ({ world, params }) => Object.assign(byId(world.kept, params["id"], "sentence"), { offered: false, everybody: true, yours: false }),
  "DELETE /kept/:id/share": ({ world, params }) => Object.assign(byId(world.kept, params["id"], "sentence"), { everybody: false, yours: true }),
  "POST /jobs/:id/suggestion": ({ world, params, body, now }) => {
    const { detail } = found(world.jobs.find((each) => each.detail.id === params["id"]), "job");
    const { text, words } = found(detail.suggestion ?? undefined, "suggestion");
    if ((body as SuggestionAnswer).keep) keep(world, { text, suggested: true, evidence: words, job_id: detail.id, job_title: detail.title }, now);
    detail.suggestion = null;
  },
  "DELETE /jobs/:id/kept/:kept": ({ world, params }) => {
    const { detail } = found(world.jobs.find((each) => each.detail.id === params["id"]), "job");
    detail.kept_used = detail.kept_used.filter((each) => each.id !== params["kept"]);
  },

  "GET /learning": ({ world }) => world.report,
  "GET /prompts": ({ world }) => world.prompts,
  "GET /prompts/trials": ({ world }) => world.promptTrials,
  "POST /prompts/:name/activate": ({ world, params, body }) => {
    const { version: wanted, model = "" } = body as PromptActivate;
    const versions = world.prompts.filter((each) => each.name === params["name"]);
    const inScope = versions.filter((each) => each.model === model);
    for (const each of inScope) each.active = each.version === wanted;
    // The shipped words are in use for all while nothing takes their place for all.
    const shipped = found(versions[0], "prompt");
    shipped.active = !versions.some((each) => each !== shipped && each.active && each.model === "");
    return versions;
  },

  "GET /system": ({ world }) => world.system,
};

const asVersion = (sentence: Kept, when: string): KeptVersion => ({
  version: sentence.version,
  text: sentence.text,
  about: sentence.about,
  kinds: sentence.kinds,
  author: ME,
  created_at: when,
});

function keep(world: World, more: Pick<Kept, "text"> & Partial<Kept>, now: string): Kept {
  const sentence: Kept = {
    id: newId("ke"),
    about: "result",
    kinds: [],
    yours: true,
    everybody: false,
    offered: false,
    by: ME,
    version: 1,
    suggested: false,
    job_id: null,
    job_title: "",
    evidence: "",
    trial: null,
    last_used_at: null,
    created_at: now,
    ...more,
  };
  world.kept.unshift(sentence);
  return sentence;
}

function reword(world: World, sentence: Kept, next: Pick<Kept, "text" | "about" | "kinds">, now: string): Kept {
  const versions = (world.keptVersions[sentence.id] ??= [asVersion(sentence, sentence.created_at)]);
  Object.assign(sentence, next, { version: sentence.version + 1, trial: sentence.offered ? newTrial(sentence.id, now) : null });
  versions.unshift(asVersion(sentence, now));
  return sentence;
}

function refuseKey(text: string): void {
  if (/sk-\w{8,}/.test(text)) {
    throw new Refusal(422, "invalid", "This has a password or a key in it, and models would read it. Leave it out.");
  }
}

/** Drops fields that were left empty, which mean "leave it as it is". */
function given(edit: unknown): object {
  return Object.fromEntries(Object.entries(edit as object).filter(([, value]) => value !== null && value !== undefined));
}
