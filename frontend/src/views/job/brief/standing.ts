import type { Check, Clause, JobDetail } from "@/api/contract";

/** What is unusual about a line, in words. Nothing where all is as it should be, or where nobody can tell yet. */
export interface Mark {
  words: string;
  tone: "failed" | "assumed" | "plain";
  /** The check that says so. */
  check?: Check;
}

const RESTS: ReadonlySet<JobDetail["status"]> = new Set(["waiting", "paused", "complete", "partial", "blocked"]);

/** While a job works, a check that failed is about to be repaired, so only one at rest says how its lines stand. */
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
