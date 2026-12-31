import type { Ask, Check, Clause, Digest, JobDetail } from "@/api/contract";

/** What is unusual about a line, in words. Nothing where all is as it should be, or where nobody can tell yet. */
export interface Mark {
  words: string;
  tone: "failed" | "assumed" | "yours" | "dobby" | "plain";
  /** The check that says so. */
  check?: Check;
}

/** Who has to do something about a line, or what somebody decided about it. */
export function digestMark({ id }: Clause, { asks, still_to_do: toDo }: Digest, mayAct: boolean): Mark | null {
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

const RESTS: ReadonlySet<JobDetail["status"]> = new Set(["waiting", "paused", "complete", "partial", "blocked", "cancelled"]);

/** How the checks of a line came out, in an earlier round or a job that was stopped, where nothing can be done about it. */
export function checkMark(clause: Clause, { checks, status }: Pick<JobDetail, "checks" | "status">): Mark | null {
  if (!RESTS.has(status)) return null;
  const own = checks.filter((check) => check.clause_id === clause.id);
  const first = (...wanted: Check["status"][]) => own.find((check) => wanted.includes(check.status));
  const failed = first("failed");
  if (failed) return { words: "Not met", tone: "failed", check: failed };
  const unsure = first("could_not_run");
  if (unsure) return { words: "Could not be checked", tone: "plain", check: unsure };
  // Before the end a check that has yet to be made is no news.
  const unmade = status === "waiting" || status === "paused" ? undefined : first("not_run", "stale", "running");
  return unmade ? { words: "Not checked", tone: "plain", check: unmade } : null;
}

/** Whose a kept sentence is: "your preferences", "Mara Lindqvist’s preferences", "what everybody’s jobs go by". */
export const keptWords = (by: string, me: string | undefined): string =>
  by === "" ? "what everybody’s jobs go by" : by === me ? "your preferences" : `${by}’s preferences`;

/** Supplied by Dobby, and nobody has said anything about it. An answer or an instruction settles it, in the person's own words. */
export const isGuess = (clause: Clause): boolean => clause.origin === "assumed" && clause.changed_by.length === 0;

/** Dobby made it from what was said after the request, and nobody has looked at it since. */
export const isReadLater = (clause: Clause): boolean => clause.origin === "read" && clause.command_id !== null;

export function originMark(clause: Clause, me: string | undefined): Mark | null {
  // The line keeps its text, and what was said about it since stands under Why.
  if (clause.changed_by.length > 0) return { words: "Changed by what you said", tone: "plain" };
  switch (clause.origin) {
    case "assumed":
      return { words: "Dobby assumed", tone: "assumed" };
    case "kept":
      return { words: `From ${keptWords(clause.kept_by, me)}`, tone: "plain" };
    case "read":
      // The lines of the request itself are the usual. One made from later words is worth a look.
      return isReadLater(clause) ? { words: "Read from your words", tone: "plain" } : null;
    default:
      return null;
  }
}
