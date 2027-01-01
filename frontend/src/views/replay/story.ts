import type { ActionStatus, CheckStatus, ClaimKind, CommandKind, DeliverableKind, JobDetail, JobStatus, ModelInfo, Phase, Support, TraceEvent } from "@/api/contract";
import { modelName } from "@/lib/models";
import { formatMoney } from "@/lib/money";
import { clock, count, duration, fullMoment } from "@/lib/time";
import { actionStatusWords, commandWords, jobStatusWords, list, phrase, purposeWords } from "@/lib/words";
import { putTogether } from "@/views/job/brief/standing";
import { answerOf, askOf, isPerson } from "./inputs";

/** One thing that happened, told in a sentence. */
export interface Moment {
  seq: number;
  at: string;
  title: string;
  /** What else the record has of it. */
  detail: string;
  /** Dobby supplied something nobody had said. */
  guess: boolean;
  /** The version that was saved, to be opened. */
  version: { deliverable: string; number: number } | null;
}

type Told = Partial<Omit<Moment, "seq" | "at">> & { title: string };

/** Words for what the record holds only by id come from the job itself, which may have changed since. */
export function storyOf(events: readonly TraceEvent[], job: JobDetail, models: readonly ModelInfo[] | undefined): Moment[] {
  const passed = new Map<string, string>();
  // From the end, so that a check that failed knows when it was put right.
  const repaired = new Map<number, string>();
  for (const { seq, type, data, at } of events.toReversed()) {
    if (type !== "check.finished") continue;
    const id = String(data["check_id"]);
    if (data["status"] === "passed") passed.set(id, at);
    else if (data["status"] === "failed" && passed.has(id)) repaired.set(seq, passed.get(id)!);
  }
  return events.map((event) => {
    const { seq, at } = event;
    const told = tell(event, job, models);
    const later = repaired.get(seq);
    return { seq, at, detail: "", guess: false, version: null, ...told, title: later ? `${told.title} Passed at ${clock(later)}.` : told.title };
  });
}

const phaseWords: Record<Phase, string> = {
  triage: "Dobby began to read the request.",
  brief: "Dobby began with the brief.",
  work: "Dobby began the work.",
  check: "Dobby began to check the work.",
  done: "The work ended.",
};

const statusWords: Partial<Record<JobStatus, string>> = { queued: "The job was ready to go on.", running: "Dobby was at work.", waiting: "The job waited.", paused: "The job was paused." };

const waitingWords: Record<string, string> = {
  question: "for an answer",
  approval: "for a decision",
  limit: "because a limit was reached",
  day_limit: "because the limit of the day for all jobs was reached",
  model: "for a model that works",
};

const claimKindWords: Record<ClaimKind, string> = {
  finding: "wrote down",
  calculation: "worked out",
  estimate: "estimated",
  interpretation: "concluded",
  unknown: "noted as unknown",
};

const judgedWords: Record<Support, string> = {
  not_judged: "nobody could judge it",
  supported: "its source supports it",
  partial: "its source supports only part of it",
  overstated: "it says more than its source",
  insufficient: "its source does not show it",
  contradicted: "its source contradicts it",
  error: "it could not be judged",
};

const checkWords: Partial<Record<CheckStatus, string>> = {
  passed: "A check passed",
  failed: "A check failed",
  could_not_run: "A check could not be run",
  waived: "A check was given up",
  stale: "A check has to be run again",
};

const fileWords: Partial<Record<DeliverableKind, string>> = { slides: "the slides", spreadsheet: "the workbook", interactive: "the page" };

function tell(event: TraceEvent, job: JobDetail, models: readonly ModelInfo[] | undefined): Told {
  const { type, data } = event;
  const who = isPerson(event.actor) ? event.actor : "Dobby";
  const text = (key: string) => (typeof data[key] === "string" ? data[key] : "");
  const number = (key: string) => (typeof data[key] === "number" ? data[key] : 0);
  const letters = (Array.isArray(data["letters"]) ? data["letters"].map(String) : [text("letter")]).filter(Boolean);
  const materials = list(letters.map((letter) => [letter, job.materials.find((each) => each.letter === letter)?.name].filter(Boolean).join(", ")));
  const command = job.commands.find((each) => each.id === data["command_id"]);
  const words = command?.put_together ? "“Go on”" : command?.text ? `“${phrase(command.text).replaceAll("“", "‘").replaceAll("”", "’")}”` : `“${commandWords[text("kind") as CommandKind] ?? "Instruction"}”`;
  const strand = text("title") || job.strands.find((each) => each.id === data["strand_id"])?.title || "";
  switch (type) {
    case "job.created":
      return { title: `${who} asked for this.`, detail: job.request };
    case "job.deleted":
      return { title: `${who} deleted the job.` };
    case "job.phase":
      return { title: phaseWords[text("phase") as Phase] ?? "The work went on." };
    case "job.title":
      return { title: `The job was called “${text("title")}”.` };
    case "job.status": {
      const status = text("status") as JobStatus;
      const why = waitingWords[text("waiting_for")];
      return { title: status === "waiting" && why ? `The job waited ${why}.` : (statusWords[status] ?? `${jobStatusWords[status] ?? "Finished"}.`) };
    }
    case "brief.changed": {
      const line = job.brief.clauses.find((each) => each.id === data["clause_id"]);
      if (number("version") === 1) return { title: "Dobby wrote the brief.", detail: job.brief.purpose };
      const changes = Array.isArray(data["changes"]) ? data["changes"] : [];
      if (line && changes.includes("changed by an answer")) return { title: `Line ${line.number} goes by what ${who} answered.`, detail: line.text }; // the answer is told
      const confirmed = changes.includes("confirmed");
      const title = line ? `${who} ${confirmed ? "confirmed" : line.active ? "changed" : "took out"} line ${line.number}.` : `${who} changed the brief.`;
      return { title, detail: line?.text ?? "" };
    }
    case "brief.read":
      return { title: `Dobby read what ${words} means for the brief.` };
    case "question.asked": {
      const question = job.questions.find((each) => each.id === data["question_id"]);
      if (data["asked"]) return { title: `Dobby asked: ${text("text")}`, detail: question?.why ?? "" };
      return { title: `Dobby assumed: ${question?.assumption || text("text")}`, detail: text("text") || (question?.text ?? ""), guess: true };
    }
    case "question.answered": {
      const question = job.questions.find((each) => each.id === data["question_id"]);
      return { title: sentence(`${who} answered: ${question?.answer ?? ""}`), detail: question?.text ?? "" };
    }
    case "ask.answered": {
      const ask = askOf(job, event);
      if (!ask?.given) return { title: `${who} answered a question about the result.`, detail: ask?.text ?? "" };
      return { title: sentence(`${who} answered: ${answerOf(ask)}`), detail: ask.text };
    }
    case "ask.taken_back":
      return { title: `${who} took an answer back.`, detail: askOf(job, event)?.text ?? "" };
    case "limits.changed": {
      const changes = (Array.isArray(data["changes"]) ? (data["changes"] as { field: string; before: unknown; after: unknown }[]) : []).map(changeWords);
      const what = data["part"] === "people" ? "who may see or approve this" : changes.length > 0 ? list(changes) : "the limits";
      return { title: `${who} changed ${what}.` };
    }
    case "model.changed": {
      const change = (from: string, to: string) => (text(to) ? [`from ${modelName(text(from), models)} to ${modelName(text(to), models)}`] : []);
      const work = change("from", "to").map((each) => `the model ${each}`);
      const review = change("review_from", "review_to").map((each) => `the model that judges ${each}`);
      return { title: `${who} changed ${list([...work, ...review]) || "the model"}.` };
    }
    case "command.received":
      if (!isPerson(event.actor)) return { title: "Dobby told this run to finish." };
      if (command?.put_together) return { title: `${who} pressed Go on.`, detail: putTogether(command) };
      return { title: `${who} said: ${words}`, detail: command?.passage ?? "" };
    case "command.applied":
      return { title: `Dobby took in ${words}.` };
    case "command.withdrawn":
      return { title: data["withdrawn"] === false ? `${who} let ${words} hold again.` : `${who} took back ${words}.` };
    case "command.covered":
      return { title: `${who} said which lines of the brief cover ${words}.` };
    case "command.routed":
      return { title: `Those at work heard ${words}.` };
    case "material.added":
      return { title: `${who} added ${materials || "a file"}.` };
    case "material.changed":
      return { title: `${who} changed what ${materials || "a file"} is for.` };
    case "material.told":
      return { title: `Dobby looked at ${materials || "what was added"}.` };
    case "step.started":
      return { title: `Step ${number("step")} began.` };
    case "step.finished":
      return { title: `Step ${number("step")} brought ${data["new"] === false ? "nothing new" : "something new"}.` };
    case "tool.started":
      return { title: `Dobby began to ${toolWords(text("tool"))}.` };
    case "tool.finished":
      return { title: data["ok"] === false ? `Dobby could not ${toolWords(text("tool"))}.` : `Dobby finished: ${toolWords(text("tool"))}.`, detail: text("problem") };
    case "source.added":
      return { title: `Dobby read “${text("title")}”.`, detail: text("url") };
    case "claim.added": {
      const claim = job.claims.find((each) => each.id === data["claim_id"]);
      return { title: `Dobby ${claimKindWords[text("kind") as ClaimKind] ?? "wrote down"}: ${claim?.text ?? "something it dropped later"}`, detail: `Statement ${number("number")}` };
    }
    case "claim.reviewed": {
      const claim = job.claims.find((each) => each.id === data["claim_id"]);
      return { title: `Statement ${number("number")} was judged: ${judgedWords[text("support") as Support] ?? "it was read"}.`, detail: claim?.text ?? "" };
    }
    case "conflict.found": {
      const conflict = job.conflicts.find((each) => each.id === data["conflict_id"]);
      return { title: data["resolved"] ? "Dobby settled a disagreement between sources." : "Dobby found sources that disagree.", detail: conflict?.summary ?? "" };
    }
    case "fact.changed":
      return { title: `${who} changed ${text("key") ? `“${text("key").replaceAll(/[._]/g, " ")}” from ${text("from")} to ${text("to")}` : "a figure"}.` };
    case "deliverable.added":
    case "deliverable.promised":
      return { title: `Dobby planned “${text("title")}”.` };
    case "deliverable.version": {
      const file = job.deliverables.find((each) => each.id === data["deliverable_id"]);
      const title = file && fileWords[file.kind] && job.deliverables.length === 1 ? fileWords[file.kind]! : `“${text("title")}”`;
      const version = number("version");
      return { title: version === 1 ? `${who} wrote ${title}.` : `${who} saved version ${version} of ${title}.`, detail: text("note"), version: file ? { deliverable: file.id, number: version } : null };
    }
    case "deliverable.passages":
      return { title: sentence(text("note")) || `${who} said what stays as it is.`, detail: text("title") };
    case "deliverable.rendered":
      return { title: `The pages of “${text("title") || job.deliverables.find((each) => each.id === data["deliverable_id"])?.title || "a file"}” were drawn.`, detail: number("pages") > 0 ? count(number("pages"), "page") : "" };
    case "deliverable.stale":
      return { title: `“${text("title")}” no longer agreed with the rest.`, detail: text("reason") };
    case "changes.ready":
      return { title: "The changed lines were compared with what was given." };
    case "reproduced":
      return { title: data["ok"] === false ? "Dobby could not bring about the fault." : "Dobby brought about the fault.", detail: text("text") };
    case "check.planned":
      return { title: "Dobby planned the checks." };
    case "check.started":
      return { title: `A check began: ${checkName(job, text("check_id"))}.` };
    case "check.finished":
      return { title: `${checkWords[text("status") as CheckStatus] ?? "A check ended"}: ${phrase(text("name") || checkName(job, text("check_id")))}.`, detail: text("summary") || text("reason") };
    case "action.proposed":
      return { title: `Dobby asked to do this: ${text("title")}.` };
    case "action.decided":
      return { title: `${who} ${text("status") === "denied" ? "refused" : "approved"}: ${text("title")}.` };
    case "action.started":
      return { title: `Dobby began: ${text("title")}.` };
    case "action.finished":
    case "action.voided":
      return { title: `${text("title")}: ${lower(actionStatusWords[text("status") as ActionStatus] ?? "no longer valid")}.` };
    case "strand.started":
      return { title: `${data["role"] === "assistant" ? "An assistant" : "Dobby"} began: ${strand}.` };
    case "strand.told":
      return { title: `The assistant for “${strand}” was told something.`, detail: command?.text ?? text("text") };
    case "strand.read":
      return { title: `The assistant for “${strand}” read what it was told.`, detail: command?.text ?? "" };
    case "strand.returned":
      return { title: `${words} came too late for the assistant, and went to Dobby.` };
    case "strand.finished":
      return { title: `${text("status") === "failed" ? "An assistant gave up" : "An assistant ended"}: ${strand}.` };
    case "round.opened":
      return { title: `${who} went on with this job.`, detail: command?.text ?? "" };
    case "round.closed":
      return { title: `Round ${number("number")} ended.` };
    case "round.restored":
      return { title: `${who} went back to how it was after round ${number("number")}.` };
    case "closing.started":
      return { title: "Dobby began to finish, before time or money ran out." };
    case "milestone":
    case "decision":
      return {
        title: sentence(text("text")),
        detail: job.decisions.find((each) => each.id === data["id"] || each.text === data["text"])?.rationale ?? "",
      };
    case "notice":
      return { title: sentence(text("text")) || "Dobby sent a notice." };
    case "choice.weighed":
      return { title: sentence(`Dobby weighed the options: ${text("result")}`) };
    case "choice.changed":
      return { title: `${who} said how much ${text("criterion")} counts.`, detail: text("result") };
    case "stall.entered":
      return { title: `${count(number("steps"), "step")} brought nothing new.`, detail: text("obstacle") };
    case "stall.left":
      return { title: "Dobby found something new again." };
    case "spend":
      return {
        title: typeof data["usd"] === "string" ? `Dobby paid ${formatMoney(data["usd"])}.` : "Dobby paid an amount nobody reported.",
        detail: [purposeWords[text("purpose") as keyof typeof purposeWords], text("model") && modelName(text("model"), models)].filter(Boolean).join(", "),
      };
    case "model.called":
      return { title: `Dobby asked ${modelName(text("model"), models)}.` };
    case "model.degraded":
      return { title: sentence(text("note")) || "Dobby went on without something the model cannot do.", detail: text("reason") };
    case "gateway.changed":
    case "settings.changed":
      return { title: `${who} changed the setup.` };
    case "kept.changed":
      return { title: `${who} changed what is kept for later jobs.` };
    case "kept.suggested":
      return { title: "Dobby suggested keeping something for later jobs." };
    case "kept.answered":
      return { title: data["keep"] ? `${who} kept it for later jobs.` : `${who} did not want to keep it.` };
    case "kept.dropped":
      return { title: `${who} left a kept sentence out of this job.` };
    case "prompt.changed":
      return { title: `${who} changed how Dobby is instructed.` };
    case "standing.changed":
      return { title: `${who} changed the standing work this belongs to.` };
    case "outcome": {
      const [status, headline] = [jobStatusWords[text("status") as JobStatus] ?? "Finished", sentence(text("headline"))];
      return { title: headline.startsWith(status) ? headline : `${status}. ${headline}`.trim() };
    }
    case "verdict":
      return { title: `${who} said that this was ${data["correct"] ? "right" : "wrong"}.` };
    default:
      return { title: sentence(type.replaceAll(/[._]/g, " ").replace(/^./, (first) => first.toUpperCase())) };
  }
}

const fieldWords: Record<string, { name: string; value?: (value: string) => string }> = {
  budget_usd: { name: "the money", value: formatMoney },
  working_minutes: { name: "the working time", value: (minutes) => duration(Number(minutes) * 60) },
  deadline_at: { name: "the deadline", value: fullMoment },
  as_of: { name: "the day the sources may go up to" },
  freshness_days: { name: "how old a source may be" },
  source_mode: { name: "which sources may be used" },
  allowed_domains: { name: "which sites may be used" },
  blocked_domains: { name: "which sites may not be used" },
  permissions: { name: "what Dobby may do" },
  allowed_models: { name: "which models may be used" },
};

/** One limit: "the money from $8.00 to $12.00". */
function changeWords({ field, before, after }: { field: string; before: unknown; after: unknown }): string {
  const { name, value } = fieldWords[field] ?? { name: "the limits" };
  if (!value) return name;
  const said = (one: unknown) => (typeof one === "string" || typeof one === "number" ? value(String(one)) : "");
  if (said(before) && said(after)) return `${name} from ${said(before)} to ${said(after)}`;
  return said(after) ? `${name} to ${said(after)}` : `${name}, which has no limit of its own now`;
}

const toolWords = (tool: string) => tool.replaceAll("_", " ") || "use a tool";
const checkName = (job: JobDetail, id: string) => job.checks.find((check) => check.id === id)?.name ?? "one that is no longer needed";
const lower = (words: string) => words.replace(/^./, (first) => first.toLowerCase());
const sentence = (words: string) => (words === "" || /[.?!”]$/.test(words) ? words : `${words}.`);

/** "Version 1", "Versions 1 and 2", "Versions 1 to 3". */
export const spanWords = (what: string, first: number, last: number): string =>
  first === last ? `${what} ${first}` : `${what}s ${first} ${last === first + 1 ? "and" : "to"} ${last}`;
