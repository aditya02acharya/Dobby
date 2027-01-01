import type { Action, Digest, JobDetail, Spot } from "@/api/contract";
import { count } from "@/lib/time";
import { needWords } from "@/lib/words";
import { isMade } from "../brief/standing";

/** The line under the title. Each part stands only when something was recorded for it. */
export interface Line {
  worth: Worth | null;
  /** What has left Dobby and cannot be taken back. */
  sent: readonly Action[];
  needs: string;
  /** What came of it, in the words of a model or of the job. */
  came: string;
  /** Without such words, the first place to look at. */
  look: Named | null;
}

/** A place with the name that `spots.ts` gives it. */
export interface Named {
  name: string;
  spot: Spot | null;
  key: string;
}

export interface Worth {
  words: "Dobby can fix:" | "Not checked yet:" | "There is no result.";
  places: Named[];
  more: number;
}

const NAMED = 2;

export interface LineFacts {
  job: Pick<JobDetail, "status" | "mode" | "deliverables" | "actions" | "outcome" | "news" | "standing_id">;
  digest: Digest;
  /** Questions that nobody has answered, and those of them that the reader may answer. */
  open: number;
  mine: number;
  /** Something was decided, and Dobby has not begun with it. */
  hasDecided: boolean;
}

export function lineOf({ job, digest, open, mine, hasDecided }: LineFacts): Line {
  const isComplete = job.status === "complete";
  if (isComplete && job.mode === "direct") return { worth: null, sent: [], needs: "", came: "", look: null };
  const isDone = open === 0 && digest.still_to_do.length === 0 && (isComplete || hasDecided);
  // What the agent said with it can name what it left open, and nothing here has read that.
  const nothing = job.outcome?.said ? needWords(0) : "No open questions.";
  const came = (job.standing_id !== null && job.news) || digest.came_of_it;
  const first = digest.look_at.findIndex(({ head, spot }) => head !== "" && spot !== null);
  const place = digest.look_at[first];
  return {
    worth: worthOf(job, digest),
    sent: job.actions.filter(({ id }) => job.outcome?.sent.includes(id)),
    needs: mine > 0 ? needWords(mine) : open > 0 ? `${count(open, "question")} ${open === 1 ? "is" : "are"} not decided.` : isDone ? `${nothing}${isComplete ? "" : " The changes are not made yet."}` : "",
    came,
    look: came === "" && place ? { name: place.head, spot: place.spot, key: `look${first}` } : null,
  };
}

/** What is wrong, or only unchecked, by name. */
export function worthOf(job: LineFacts["job"], { still_to_do: toDo }: Digest): Worth | null {
  if (job.status === "cancelled") return null; // the stamp says it
  const wentOut = job.actions.some((action) => action.status === "confirmed" || action.status === "unknown");
  if (!wentOut && !isMade(job)) return { words: "There is no result.", places: [], more: 0 };
  const hasWrong = toDo.some(({ unchecked }) => !unchecked);
  const named = toDo.flatMap(({ names, spots, unchecked }, entry) =>
    unchecked === hasWrong ? [] : names.map((name, at): Named => ({ name, spot: spots[at] ?? null, key: `todo${entry}.${at}` })),
  );
  const places = named.filter(({ name }, at) => named.findIndex((other) => other.name === name) === at);
  if (places.length === 0) return null;
  return { words: hasWrong ? "Dobby can fix:" : "Not checked yet:", places: places.slice(0, NAMED), more: Math.max(0, places.length - NAMED) };
}
