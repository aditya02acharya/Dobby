import type { ActionStatus, CheckStatus, ClaimKind, CommandKind, JobDetail, JobStatus, ModelInfo, Phase, Support, TraceEvent } from "@/api/contract";
import { checkWord } from "@/lib/checks";
import { modelName } from "@/lib/models";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import { actionStatusWords, commandWords, jobStatusWords, purposeWords } from "@/lib/words";

/** One thing that happened, told in words. */
export interface Moment {
  seq: number;
  at: string;
  /** Who did it, when that was a person. */
  by: string | null;
  title: string;
  detail: string;
  /** Left out until somebody asks for every event: single payments, steps and calls. */
  small: boolean;
  /** Marked along the scrubber: a person's word, a decision, a version, an end. */
  turning: boolean;
  /** A check failed. The only thing here that is ever red. */
  failed: boolean;
}

/** Words for what the record holds only by id come from the job itself, which may have changed since. */
export function momentOf(event: TraceEvent, job: JobDetail, models: readonly ModelInfo[] | undefined): Moment {
  const told = tell(event, job, models);
  return {
    seq: event.seq,
    at: event.at,
    by: NOT_A_PERSON.has(event.actor) ? null : event.actor,
    title: told.title,
    detail: told.detail ?? "",
    small: told.small ?? false,
    turning: told.turning ?? false,
    failed: event.type === "check.finished" && event.data["status"] === "failed",
  };
}

const NOT_A_PERSON = new Set(["agent", "engine", "system", "reviewer", "worker", "gateway", ""]);

type Told = { title: string; detail?: string | undefined; small?: boolean; turning?: boolean };

const phaseWords: Record<Phase, string> = {
  triage: "Reading the request",
  brief: "Agreeing the brief",
  work: "Doing the work",
  check: "Checking the work",
  done: "Finished",
};

/** Moments, where the job itself says how things are. */
const startedWords: Partial<Record<JobStatus, string>> = { running: "Started work", waiting: "Waited" };

const waitingWords: Record<string, string> = {
  question: "for an answer",
  approval: "for a decision",
  limit: "because a limit is reached",
  day_limit: "because today's limit for all jobs is reached",
  model: "for a model that works",
};

const claimKindWords: Record<ClaimKind, string> = {
  finding: "Wrote down",
  calculation: "Worked out",
  estimate: "Estimated",
  interpretation: "Concluded",
  unknown: "Does not know",
};

const judgedWords: Record<Support, string> = {
  not_judged: "not judged",
  supported: "its source supports it",
  partial: "its source supports only part of it",
  overstated: "it says more than its source",
  insufficient: "its source does not show it",
  contradicted: "its source contradicts it",
  error: "it could not be judged",
};

function tell({ type, data }: TraceEvent, job: JobDetail, models: readonly ModelInfo[] | undefined): Told {
  const text = (key: string) => (typeof data[key] === "string" ? data[key] : "");
  const number = (key: string) => (typeof data[key] === "number" ? data[key] : 0);
  switch (type) {
    case "job.created":
      return { title: "The job was asked for", detail: job.request, turning: true };
    case "job.phase":
      return { title: phaseWords[text("phase") as Phase] ?? "A new phase" };
    case "job.title":
      return { title: `Named it “${text("title")}”`, small: true };
    case "job.status": {
      const status = text("status") as JobStatus;
      const why = waitingWords[text("waiting_for")];
      return { title: status === "waiting" && why ? `Waited ${why}` : startedWords[status] ?? jobStatusWords[status] ?? status };
    }
    case "brief.changed":
      return number("version") === 1
        ? { title: "Wrote the brief", detail: job.brief.purpose, turning: true }
        : { title: `The brief became version ${number("version")}` };
    case "question.asked":
    case "question.answered": {
      const question = job.questions.find((each) => each.id === data["question_id"]);
      return type === "question.asked"
        ? { title: `${data["asked"] ? "Asked" : "Dobby assumed something about"}: ${text("text")}`, detail: question?.why }
        : { title: `Answered: ${question?.answer ?? ""}`, detail: question?.text, turning: true };
    }
    case "limits.changed":
      return { title: "The limits changed" };
    case "model.changed":
      return { title: "Another model was chosen" };
    case "command.received":
    case "command.applied": {
      const command = job.commands.find((each) => each.id === data["command_id"]);
      const words = command?.text || commandWords[text("kind") as CommandKind] || "An instruction";
      return type === "command.received"
        ? { title: `Told Dobby: ${words}`, detail: command?.passage ?? "", turning: true }
        : { title: `Applied at step ${number("step")}: ${words}` };
    }
    case "step.started":
      return { title: `Step ${number("step")} began`, small: true };
    case "step.finished":
      return { title: data["new"] === false ? "The step brought nothing new" : "The step brought something new", small: true };
    case "tool.started":
      return { title: `Started ${toolWords(text("tool"))}`, small: true };
    case "tool.finished":
      return { title: `${data["ok"] === false ? "Could not finish" : "Finished"} ${toolWords(text("tool"))}`, detail: text("problem"), small: data["ok"] !== false };
    case "source.added":
      return { title: `Read “${text("title")}”`, detail: text("url") };
    case "claim.added": {
      const claim = job.claims.find((each) => each.id === data["claim_id"]);
      const made = claimKindWords[text("kind") as ClaimKind] ?? "Wrote down";
      return { title: claim ? `${made}: ${claim.text}` : `${made} something it dropped later`, detail: `Claim ${number("number")}` };
    }
    case "claim.reviewed": {
      const claim = job.claims.find((each) => each.id === data["claim_id"]);
      return { title: `Judged claim ${number("number")}: ${judgedWords[text("support") as Support] ?? ""}`, detail: claim?.text };
    }
    case "conflict.found": {
      const conflict = job.conflicts.find((each) => each.id === data["conflict_id"]);
      return { title: data["resolved"] ? "Settled a disagreement" : "Found sources that disagree", detail: conflict?.summary };
    }
    case "fact.changed":
      return { title: `Changed a shared figure from ${String(data["from"])} to ${String(data["to"])}`, detail: text("key") };
    case "deliverable.added":
      return { title: `Planned ${text("title")}` };
    case "deliverable.version":
      return { title: `Saved version ${number("version")} of ${text("title")}`, detail: text("note"), turning: true };
    case "deliverable.passages":
      return { title: text("note"), detail: text("title") };
    case "deliverable.rendered":
      return { title: "Drew its pages", detail: count(number("pages"), "page"), small: true };
    case "deliverable.stale":
      return { title: `${text("title")} no longer agrees with the rest`, detail: text("reason") };
    case "check.planned":
      return { title: "Planned the checks", small: true };
    case "check.started":
      return { title: `Started a check: ${checkName(job, text("check_id"))}`, small: true };
    case "check.finished": {
      const status = text("status") as CheckStatus;
      const name = text("name") || checkName(job, text("check_id"));
      return { title: `${capital(checkWord(status) ?? status)}: ${name}`, detail: text("summary") || text("reason"), turning: status === "failed" };
    }
    case "action.proposed":
    case "action.decided":
    case "action.started":
    case "action.finished":
    case "action.voided":
      return {
        title: text("title"),
        detail: actionStatusWords[text("status") as ActionStatus] ?? "",
        turning: type === "action.decided" || type === "action.finished",
      };
    case "strand.started":
      return { title: `${data["role"] === "assistant" ? "An assistant began" : "Began"}: ${text("title")}` };
    case "strand.finished":
      return { title: `Ended: ${text("title")}`, detail: text("status") === "failed" ? "It failed" : "" };
    case "milestone":
      return { title: text("text"), turning: true };
    case "decision":
      return { title: text("text"), detail: job.decisions.find((each) => each.id === data["id"] || each.text === data["text"])?.rationale, turning: true };
    case "notice":
      return { title: text("text") || "Sent a notice" };
    case "stall.entered":
      return { title: `${count(number("steps"), "step")} without anything new`, detail: text("obstacle"), turning: true };
    case "stall.left":
      return { title: "Found something new again" };
    case "spend":
      return {
        title: typeof data["usd"] === "string" ? `Paid ${formatMoney(data["usd"])}` : "Paid an amount nobody reported",
        detail: [purposeWords[text("purpose") as keyof typeof purposeWords], text("model") && modelName(text("model"), models)].filter(Boolean).join(", "),
        small: true,
      };
    case "model.called":
      return { title: `Asked ${modelName(text("model"), models)}`, small: true };
    case "model.degraded":
      return { title: text("note") || "Went on without something the model cannot do" };
    case "outcome":
      return { title: text("headline"), detail: jobStatusWords[text("status") as JobStatus] ?? "", turning: true };
    case "verdict":
      return { title: data["correct"] ? "Said that this was right" : "Said that this was wrong", turning: true };
    default:
      return { title: capital(type.replaceAll(/[._]/g, " ")), small: true };
  }
}

const toolWords = (tool: string) => tool.replaceAll("_", " ") || "a tool";
const checkName = (job: JobDetail, id: string) => job.checks.find((check) => check.id === id)?.name ?? "one that is no longer needed";
const capital = (words: string) => words.replace(/^./, (first) => first.toUpperCase());

/** Everything that was so at one point, and nothing that came later. */
export interface Standing {
  step: number;
  status: JobStatus;
  spentUsd: number;
  briefVersion: number;
  /** Ids, in the order they came. */
  sources: readonly string[];
  claims: readonly string[];
  /** The newest verdict on each passage, by its id. */
  verdicts: ReadonlyMap<string, Support>;
  decisions: readonly { at: string; text: string }[];
  openQuestions: readonly string[];
  checks: ReadonlyMap<string, CheckStatus>;
  /** Number of the version that was current, by the id of the file. The one saved last is last. */
  versions: ReadonlyMap<string, number>;
}

/** Reads the record up to and including one event. */
export function standingAt(events: readonly TraceEvent[], seq: number): Standing {
  const paid = new Map<string, number>();
  const sources = new Set<string>();
  const claims = new Set<string>();
  const verdicts = new Map<string, Support>();
  const decisions: { at: string; text: string }[] = [];
  const questions = new Set<string>();
  const checks = new Map<string, CheckStatus>();
  const versions = new Map<string, number>();
  let [step, briefVersion] = [0, 0];
  let status: JobStatus = "queued";

  for (const { seq: number, type, data, at } of events) {
    if (number > seq) break;
    const id = (key: string) => String(data[key]);
    switch (type) {
      case "step.started":
        step = Number(data["step"]);
        break;
      case "job.status":
        status = data["status"] as JobStatus;
        break;
      case "brief.changed":
        briefVersion = Number(data["version"]);
        break;
      case "spend":
        // A better figure for the same call can arrive later, and replaces the first.
        paid.set(id("entry_id"), Number(data["usd"] ?? 0));
        break;
      case "source.added":
        sources.add(id("source_id"));
        break;
      case "claim.added":
        claims.add(id("claim_id"));
        break;
      case "claim.reviewed":
        verdicts.set(id("evidence_id"), data["support"] as Support);
        break;
      case "decision":
      case "milestone":
        decisions.push({ at, text: id("text") });
        break;
      case "question.asked":
        questions.add(id("question_id"));
        break;
      case "question.answered":
        questions.delete(id("question_id"));
        break;
      case "check.planned":
        for (const added of listed(data["added"])) checks.set(added, "not_run");
        for (const stale of listed(data["stale"])) checks.set(stale, "stale");
        for (const removed of listed(data["removed"])) checks.delete(removed);
        break;
      case "check.started":
        checks.set(id("check_id"), "running");
        break;
      case "check.finished":
        checks.set(id("check_id"), data["status"] as CheckStatus);
        break;
      case "deliverable.version":
        versions.delete(id("deliverable_id"));
        versions.set(id("deliverable_id"), Number(data["version"]));
        break;
    }
  }
  const spentUsd = [...paid.values()].reduce((sum, usd) => sum + usd, 0);
  return { step, status, spentUsd, briefVersion, sources: [...sources], claims: [...claims], verdicts, decisions, openQuestions: [...questions], checks, versions };
}

const listed = (value: unknown): string[] => (Array.isArray(value) ? value.map(String) : []);
