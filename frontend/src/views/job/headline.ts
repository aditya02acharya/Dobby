import type { Attention, Check, Command, JobDetail } from "@/api/contract";
import type { LiveText } from "@/events/live";
import { fileOfDraft } from "@/events/live";
import { clock, durationInFull, pastAfterVerb } from "@/lib/time";
import { goesOn, list, needWords, numberWord } from "@/lib/words";
import { assistantsOf, isAtWork } from "./assistants/atWork";
import { isMade, isRepaired, newestOf } from "./brief/standing";

// The line under the title while a job has not ended: how it stands, then whether anybody is needed.
// `digest/standing.ts` has the one for a job that ended.

export interface Headline {
  how: string;
  /** Printed in bold: something holds the job up, or is asked. */
  needs: string;
  rest: string;
}

export interface HeadFacts {
  job: JobDetail;
  live: LiveText | null;
  now: number;
  /** All of Dobby stands still since then. */
  stoppedSince: string | null;
  /** What the desk has about this job. */
  items: readonly Pick<Attention, "kind" | "text" | "may_answer">[];
  mayAct: boolean;
}

/** How long something may be away before another could take over. As `_PATIENCE` in `jobs/attention.py`. */
const PATIENCE = 30;
const minutesSince = (since: string, now: number): number => Math.max(1, Math.round((now - Date.parse(since)) / 60_000));

/** What the desk says about something that is away. It goes on saying so while Dobby tries it again. */
export const awayOn = <T extends Pick<Attention, "kind">>(items: readonly T[]): T | undefined => items.find(({ kind }) => kind === "outage" || kind === "away");

export const isAwayLong = ({ away, status }: Pick<JobDetail, "away" | "status">, now: number): boolean => away !== null && goesOn({ status }) && minutesSince(away.since, now) >= PATIENCE;

/** What a person decides. The desk also lists what only stands still by itself. */
const ASKS: ReadonlySet<Attention["kind"]> = new Set(["question", "approval", "unknown_action"]);

/** The pause of a person that still holds. Without one, Dobby stopped the job itself after faults, and that has buttons of its own. */
export function pauseOf({ status, commands }: Pick<JobDetail, "status" | "commands">): Command | undefined {
  const last = commands.findLast(({ kind, status: read }) => MOVES.has(kind) && read === "applied");
  return status === "paused" && last?.kind === "pause" ? last : undefined;
}
const MOVES: ReadonlySet<Command["kind"]> = new Set(["pause", "resume", "finish"]);

/** The end follows from who moves the job next, and from nothing else. A job that stands never says that there is nothing to do. */
export function headlineOf(facts: HeadFacts): Headline {
  const { job, items, now, mayAct } = facts;
  const how = howOf(facts);
  const names = list(job.may_answer, "or") || "somebody who may decide";
  const asked = items.filter(({ kind }) => ASKS.has(kind));
  if (!goesOn(job)) {
    // An answer alone does not start it again.
    if (pauseOf(job)) {
      const mine = asked.filter((item) => item.may_answer).length;
      return { how, needs: asked.length > 0 ? questionsFor(asked, names) : "", rest: mine > 0 ? `Answer ${mine === 1 ? "it" : "them"}, then press Go on.` : "It stays paused until somebody presses Go on." };
    }
    // The limit of the day for all jobs is the one wait that ends without anybody.
    if (items.length > 0 && items.every(({ kind }) => kind === "day_limit")) return { how, needs: "", rest: `It goes on by itself tomorrow.${mayAct ? " You can help." : ""}` };
    // Whoever asked for a job may not be the one who approves what it sends.
    const mine = items.length === 0 ? mayAct && !job.actions.some(({ status }) => status === "proposed") : items.some((item) => item.may_answer);
    return { how, needs: mine ? needWords(Math.max(1, items.length)) : `It waits for ${names}.`, rest: mine ? "Nothing goes on until you answer." : "" };
  }
  if (facts.stoppedSince !== null) return { how, needs: "", rest: "" };
  if (asked.length > 0) return { how, needs: questionsFor(asked, names), rest: "Dobby goes on meanwhile." };
  if (job.stall || isAwayLong(job, now) || awayOn(items)) return { how, needs: "", rest: mayAct ? "You can help." : "" };
  // A red mark beside "Nothing for you to do" would leave open who puts it right. Not every repair succeeds.
  return { how, needs: "", rest: `${how !== REPAIRS && how !== NEXT && job.checks.some(isRepaired) ? `${job.phase === "check" && !job.away ? "After that Dobby" : "Dobby"} tries to repair what is not met. ` : ""}Nothing for you to do.` };
}

const REPAIRS = "Dobby is working on what is not met.";
const NEXT = "Dobby is working on a new version. What you see is the one before it.";

const questionsFor = (asked: HeadFacts["items"], names: string): string =>
  `${numberWord(asked.length)} question${asked.length === 1 ? "" : "s"} for ${asked.some((item) => item.may_answer) ? "you" : names}.`;

const AWAY = {
  model: "The model does not answer.",
  sandbox: "The place where Dobby runs programs does not answer.",
  "": "Something that Dobby needs does not answer.",
};

/** How it stands for the next minutes. First match wins, and a clock time stays true where "in 4 minutes" does not. */
function howOf({ job, live, now, stoppedSince, items }: HeadFacts): string {
  if (stoppedSince !== null && goesOn(job)) return `Stands still since ${clock(stoppedSince)}.`;
  const newest = newestOf(job);
  const nothing = isMade(job) ? "" : " Nothing is made yet.";
  if (job.status === "paused") {
    const fault = items.find(({ kind }) => kind === "fault")?.text;
    const pause = pauseOf(job);
    return `${fault ?? (pause ? `${pause.by} paused it ${pastAfterVerb(pause.at, now)}.` : job.activity)}${nothing}`;
  }
  // Once something was checked, what is wrong or only unchecked stands here by name.
  if (job.status === "waiting") {
    if (nothing) return nothing.trim();
    // What waits for a yes says it itself, with what follows from it.
    return isUntouched(job) && !items.some((item) => item.kind === "approval" && item.may_answer) ? "There is a draft, not checked yet." : "";
  }
  if (job.away) return `${AWAY[job.away.with]} Dobby tries again at ${clock(job.away.tries_again_at)}.${nothing}`;
  if (job.status === "queued") return `It waits for its turn.${nothing}`;
  if (job.phase === "triage") return "Dobby is reading what you asked for, and makes numbered lines of it.";
  if (job.stall) return `Dobby is stuck: nothing new for ${durationInFull(minutesSince(job.stall.since, now))}.${nothing}`;
  const away = awayOn(items);
  if (away) return `${away.text}${nothing}`;
  if (job.phase === "check") return nothing ? `Being checked now.${nothing}` : `The draft is being checked ${job.checks.some(isOutdated) ? "again after a change" : "now"}.`;
  const drafted = live && fileOfDraft(job, live);
  if (drafted) {
    if (job.mode === "direct") return "The answer is being written now.";
    const isNew = job.deliverables.some((each) => each.id === drafted && each.current_version > 0);
    return `${isNew ? "A new version" : newest ? "Another file" : "The first version"} is being made now.`;
  }
  if (!newest) {
    const busy = assistantsOf(job).filter(({ status }) => status === "running").length;
    return `${busy === 0 ? "Dobby is" : `${numberWord(busy)} assistant${busy === 1 ? " is" : "s are"}`} at work.${nothing}`;
  }
  const round = job.rounds.at(-1);
  if (round && job.round > 1 && newest.created_at < round.opened_at) return NEXT;
  if (job.checks.some(isRepaired)) return REPAIRS;
  if (job.checks.some(isOutdated)) return "Changed since it was checked. Dobby checks it again when it has finished.";
  return newest.number === 1 ? "There is a first version, not checked yet." : "Dobby is still at it. This version is not checked yet.";
}

/** A line was checked, and the work has changed since. */
const isOutdated = ({ clause_id: line, status }: Check): boolean => line !== null && status === "stale";

/** No check has looked at what there is now. */
export const isUntouched = ({ checks }: Pick<JobDetail, "checks">): boolean => checks.every(({ status }) => status === "not_run" || status === "stale");

/** What Dobby does at this second, where no other place shows it: a draft and the assistants show it themselves. */
export function stepOf(job: JobDetail, isDrafting: boolean, said: unknown): string {
  if (job.status !== "running" || job.phase !== "work" || isDrafting || assistantsOf(job).some(isAtWork)) return "";
  return (typeof said === "string" && said) || job.activity;
}

const DOES: Record<string, string> = {
  search_web: "Searching the web",
  open_page: "Opening the page",
  read_source: "Reading the source",
  read_file: "Reading the file",
  run_code: "Running the program",
};

/** What is in the way, without the name of a tool, which means nothing to a person. */
export function obstacleWords(obstacle: string): string {
  const does = DOES[/^The same step \((\w+)\)/.exec(obstacle)?.[1] ?? ""];
  return does ? `${does} keeps giving the same result.` : obstacle.replace(/ \([^)]*\)/, "");
}
