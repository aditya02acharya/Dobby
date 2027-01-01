import type { Action, Ask, Check, Clause, Command, DeliverableVersion, Digest, JobDetail } from "@/api/contract";
import type { State } from "@/components/StandMark";
import { goesOn, hasEnded, numberWord } from "@/lib/words";
import { assistantsOf } from "../assistants/atWork";

// How each line of what was asked for stands, read from the record of the job. Every line is in one
// state, every state has one mark, and the sum above the list counts the marks and nothing else.

/** What stands under a line, in words: only what its mark cannot say. */
export interface Saying {
  words: string;
  tone: "plain" | "assumed" | "yours" | "dobby";
}

export interface LineStanding {
  clause: Clause;
  state: State;
  /** Its checks, the one that decides first. */
  checks: readonly Check[];
  says: readonly Saying[];
  /** It was said after the newest version was made, so that version cannot follow it yet. */
  isLate: boolean;
}

/** The last thing that was made. */
export function newestOf({ deliverables }: Pick<JobDetail, "deliverables">): DeliverableVersion | null {
  return deliverables.flatMap(({ versions }) => versions).toSorted((one, other) => one.created_at.localeCompare(other.created_at)).at(-1) ?? null;
}

/** What went out, or would. */
const LEAVES: ReadonlySet<Action["status"]> = new Set(["proposed", "approved", "executing", "confirmed", "unknown"]);
export const lettersOf = ({ actions }: Pick<JobDetail, "actions">): Action[] => actions.filter(({ status }) => LEAVES.has(status));

/** There is something to look at. In a job that promised no file, that is what it sends. */
export const isMade = (job: Pick<JobDetail, "deliverables" | "actions">): boolean => newestOf(job) !== null || (job.deliverables.length === 0 && lettersOf(job).length > 0);

const held = (status: Check["status"] | null): boolean => status === "passed" || status === "waived";

const RANK: readonly Check["status"][] = ["failed", "running", "could_not_run", "not_run", "stale", "waived", "passed"];
export const byRank = (one: Pick<Check, "status">, other: Pick<Check, "status">): number => RANK.indexOf(one.status) - RANK.indexOf(other.status);

export interface Reader {
  /** Their name, as the record writes it. */
  me: string | undefined;
  mayAct: boolean;
  /** What a job that ended asks and still has to do. Null where nothing can be done about it: while it works, once it was stopped, in an earlier round. */
  digest: Digest | null;
}

/** A check that was cut off when the job came to a stop is still noted as running. */
const stoppedWith = (job: Pick<JobDetail, "status">, check: Check): Check => (check.status === "running" && job.status !== "running" ? { ...check, status: "not_run" } : check);

/** First match wins. */
export function standingOf(job: JobDetail, clause: Clause, { me, mayAct, digest }: Reader): LineStanding {
  const checks = job.checks
    .filter((check) => check.clause_id === clause.id)
    .map((check) => stoppedWith(job, check))
    .toSorted(byRank);
  const isOver = hasEnded(job);
  const newest = newestOf(job);
  const [first] = checks;
  const told = digest && digestMark(clause, digest, mayAct);
  const team = assistantsOf(job).filter(({ lines }) => lines.includes(clause.number));
  // One that waits for its turn is not on it yet, and one of a job which stands still stands still with it.
  const busy = job.status === "running" ? team.filter(({ status }) => status === "running") : [];
  const late = lateWords(job, clause, newest, me);
  const isAsked = openQuestions(job).some((question) => question.clause_id === clause.id) || (digest?.asks.some((ask) => ask.given === null && ask.clause_ids.includes(clause.id)) ?? false);

  const state = ((): State => {
    if (first?.status === "failed" && !(isOver && isAsked)) return "wrong";
    if (isAsked) return "you";
    const isMet = first !== undefined && held(first.status);
    if (first?.status === "running" || (busy.length > 0 && !isMet)) return "now";
    if (isMet) return "met";
    if (!clause.required) return "none";
    return !isMade(job) || late ? "open" : "written";
  })();

  const says: Saying[] = [];
  const say = (words: string, tone: Saying["tone"] = "plain") => words && says.push({ words, tone });
  // Once it has ended the block above the work says what is wrong, and the line only whose turn it is.
  if (told) says.push(told);
  else if (first?.status === "failed" && first.accepted_in !== null) say("As you decided", "yours");
  else if (first?.status === "failed") say(first.summary);
  for (const { status, was, summary, waived_by: by, judged_again: twice } of checks) {
    if (status === "waived") say(`Accepted by ${by === me ? "you" : (by ?? "a person")}`);
    if (status === "could_not_run" && !told) say(["Could not be checked.", summary, !twice && goesOn(job) && "Dobby tries it again."].filter(Boolean).join(" "));
    if (status === "stale" && was === "failed" && !told) say("Not met before the last change");
  }
  // Their names stand where they are shown, and here they would read as things.
  if (busy.length > 0 && state !== "now") say(busy.length === 1 ? "An assistant is on it" : `${numberWord(busy.length)} assistants are on it`);
  else if (state === "open" && !newest && !isOver && team.some(({ status }) => status === "done")) say("Looked into, not used yet");
  if (isGuess(clause)) say("Dobby assumed this", "assumed");
  // The server holds the job to it, so nothing in the work has to show it.
  if (!clause.required && clause.origin === "read") say("The limits of this job see to it");
  if (clause.origin === "kept") say(`From ${keptWords(clause.kept_by, me)}`);
  say(late);
  return { clause, state, checks, says, isLate: late !== "" };
}

/** Asked while the job goes on, and answered by nobody. */
export const openQuestions = (job: Pick<JobDetail, "status" | "questions">) => (hasEnded(job) ? [] : job.questions.filter(({ asked, answer, agreed }) => asked && answer === null && !agreed));

function lateWords(job: Pick<JobDetail, "commands">, clause: Clause, newest: DeliverableVersion | null, me: string | undefined): string {
  const id = clause.changed_by.at(-1)?.command_id ?? clause.command_id;
  const said = id === null ? undefined : job.commands.find((command) => command.id === id);
  if (!newest || !said || said.at <= newest.created_at) return "";
  return `${whose(said, me)} ${clause.changed_by.length > 0 ? "changed" : "added"} this. It is not in the work yet.`;
}

/** Whoever said it, for whoever reads. */
export const whose = ({ by }: Pick<Command, "by">, me: string | undefined): string => (me === undefined || by === me ? "You" : by);

const ORDER: readonly State[] = ["wrong", "you", "now", "met", "written", "open", "none"];

/** Every mark once with its number and its words: the sum of the lines, and the key to their marks. Words that nobody has read yet are still to come. */
export function tallyOf(lines: readonly LineStanding[], isOver = false, unread = 0): { state: State; words: string }[] {
  const isChecking = lines.some(({ checks }) => checks.some(({ status }) => status === "running"));
  const many = (state: State): number => lines.filter((line) => line.state === state).length + (state === "open" ? unread : 0);
  const words: Record<State, string> = {
    wrong: "not met",
    you: "with a question",
    now: isChecking ? "being checked" : "being looked into",
    met: "met",
    written: "not checked yet",
    open: isOver ? "not made" : "still to come",
    none: many("none") === 1 ? "needs no check" : "need no check",
  };
  return ORDER.flatMap((state) => (many(state) === 0 ? [] : [{ state, words: `${many(state)} ${words[state]}` }]));
}

/** Red, and Dobby is on it: nobody has accepted it, and the same work was not judged a second time already. */
export const isRepaired = ({ status, required, accepted_in: accepted, judged_again: twice }: Pick<Check, "status" | "required" | "accepted_in" | "judged_again">): boolean => status === "failed" && required && accepted === null && !twice;

/** What Dobby checks in every job is silent. Only one that failed speaks, in a place of its own, until the job has ended. */
export const ownFailures = (job: JobDetail): Check[] =>
  hasEnded(job) ? [] : job.checks.filter((check) => check.clause_id === null && check.required && check.status === "failed" && check.accepted_in === null);

/** What binds the work until somebody takes it back. */
export const isInstruction = ({ kind, standing }: Pick<Command, "kind" | "standing">): boolean => (kind === "steer" || kind === "revise") && standing === "in_force";

/** Words that nobody has read yet. Those that were read are a line, or a change to one. */
export const unreadOf = (job: Pick<JobDetail, "commands" | "status">): Command[] => (hasEnded(job) ? [] : job.commands.filter((command) => command.status === "received" && isInstruction(command)));

/** What somebody said. They only pressed a button where Dobby put the instruction together. */
export const wordsOf = ({ put_together: isOurs, text }: Pick<Command, "put_together" | "text">): string => (isOurs ? "Go on" : text);

/** What Dobby was told with "Go on", without the opening line, which only tells that it is one. */
export const putTogether = ({ text }: Pick<Command, "text">): string => text.replace(/^Go on from the result\.\s*/, "");

/** Words are read before the next step, whatever is going on, and by a paused job not before it goes on. */
export const readsLater = ({ status }: Pick<JobDetail, "status">): string => `Dobby reads it ${status === "paused" ? "when it goes on" : "next"}.`;

/** Who has to do something about a line, or what somebody decided about it. */
export function digestMark({ id }: Clause, { asks, still_to_do: toDo }: Digest, mayAct: boolean): Saying | null {
  const about = asks.filter((ask) => ask.clause_ids.includes(id));
  const open = about.filter(({ given }) => given === null);
  if (open.some((ask) => mayAnswer(ask, mayAct))) return { words: "Waits for you", tone: "yours" };
  if (open.length > 0) return { words: "Not decided", tone: "plain" };
  if (toDo.some((entry) => entry.clause_ids.includes(id))) return { words: "Dobby still has to", tone: "dobby" };
  if (about.length === 0) return null;
  return { words: about.every(isSettled) ? "As you decided" : "Changes as you decided", tone: "yours" };
}

/** The names in `may_answer` are those of others, and only there when the reader may not. */
export const mayAnswer = ({ may_answer: others }: Ask, mayAct: boolean): boolean => mayAct && others.length === 0;

const isSettled = ({ answers, given }: Ask): boolean => typeof given?.answer === "number" && answers[given.answer]?.act === "settle";

/** Whose a kept sentence is: "your preferences", "Mara Lindqvist’s preferences", "what everybody’s jobs go by". */
export const keptWords = (by: string, me: string | undefined): string =>
  by === "" ? "what everybody’s jobs go by" : by === me ? "your preferences" : `${by}’s preferences`;

/** Supplied by Dobby, and nobody has said anything about it. An answer or an instruction settles it, in the person's own words. */
export const isGuess = (clause: Clause): boolean => clause.origin === "assumed" && clause.changed_by.length === 0;

/** Dobby made it from what was said after the request, and nobody has looked at it since. */
export const isReadLater = (clause: Clause): boolean => clause.origin === "read" && clause.command_id !== null;
