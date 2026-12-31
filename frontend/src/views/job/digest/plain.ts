import type { Check, Claim, Conflict, Digest, Gap, JobDetail, LookAt, Outcome, StillToDo } from "@/api/contract";
import { speaks } from "@/lib/speaks";
import { arrivedWords, askWords, phrase } from "@/lib/words";
import { itHappened } from "./answers";
import { isGuess } from "../brief/standing";
import { isText } from "../sheet/shape";

// A job that ended before there were digests has only its record of gaps. It is read by plain rules,
// so that it looks like any other. Once the server does this while reading, this file can go.

const nothing: Digest = { asks: [], still_to_do: [], look_at: [], minor: [], came_of_it: "" };

export interface Read {
  digest: Digest;
  /** No digest was made: nothing says yet what became of a statement in doubt. */
  isPlain: boolean;
}

/** What an ended or waiting job asks. */
export function digestOf(job: JobDetail): Read {
  const outcome = job.outcome ?? job.if_stopped_now;
  // Nobody waits for more of a job that was stopped, and while one works Dobby may still settle what it found.
  if (!outcome || job.status === "cancelled" || job.status === "running" || job.status === "queued") return { digest: nothing, isPlain: false };
  const { asks, still_to_do: toDo, look_at: places, minor, came_of_it: came } = outcome.digest;
  const isPlain = asks.length + toDo.length + places.length + minor.length === 0 && came === "";
  return { digest: isPlain ? plainly(job, outcome) : outcome.digest, isPlain };
}

const UNMADE: ReadonlySet<Check["status"]> = new Set(["stale", "not_run", "running"]);
const SETTLED: ReadonlySet<Check["status"]> = new Set(["passed", "waived"]);

function plainly(job: JobDetail, outcome: Outcome): Digest {
  const { checks, deliverables, materials } = job;
  const unwritten = new Set(deliverables.filter((each) => each.current_version === 0).map(({ id }) => id));
  const nothingWritten = unwritten.size > 0 && unwritten.size === deliverables.length;
  const found: StillToDo[] = [];
  const unmade: Check[] = [];
  const idle: string[] = [];
  for (const gap of outcome.gaps) {
    const check = checks.find(({ id }) => id === gap.check_id);
    if (check && SETTLED.has(check.status)) continue;
    if (check && UNMADE.has(check.status)) unmade.push(check, ...checks.filter(({ id }) => gap.also.includes(id)));
    // It had no file to look at. The one gap that says so stands for it.
    else if (check?.status === "could_not_run" && (nothingWritten || unwritten.has(check.deliverable_id ?? ""))) idle.push(gap.text);
    else found.push(entry(job, gap, check, found.length));
  }
  const isTheirs = (words: string) => materials.some(({ name }) => words.includes(name.replace(/\.[^.]+$/, "")));
  const told = outcome.disclosures.filter((each) => !each.startsWith("Dobby assumed"));
  return {
    asks: job.outcome ? actionsOf(job) : [],
    still_to_do: unmade.length > 0 ? [...found, checksLeft(job, unmade)] : found,
    look_at: [...guessesOf(job, outcome), ...doubtsOf(job), ...[...told.filter(isTheirs), ...outcome.not_tried].map((short) => lookAt({ short }))],
    minor: [
      ...told.filter((each) => !isTheirs(each)).map((text) => ({ text, findings: [], covers: [] })),
      ...job.conflicts.filter(({ resolved }) => !resolved).map((conflict) => ({ text: conflict.summary, findings: saysWho(job, conflict), covers: [`conflict:${conflict.id}`] })),
      ...(idle.length > 0 ? [{ text: "Some checks had nothing to look at.", findings: idle, covers: [] }] : []),
    ],
    came_of_it: cameOf(job, outcome),
  };
}

const nowhere = { note: "", unchecked: false, may_leave: false, spots: [], clause_ids: [] };
const lookAt = (more: Partial<LookAt>): LookAt => ({ head: "", short: "", note: "", act_by: null, spot: null, covers: [], ...more });

function entry(job: JobDetail, { text, to_do: act, also, clause_id: line }: Gap, check: Check | undefined, at: number): StillToDo {
  return {
    ...nowhere,
    id: `gap ${at}`,
    names: [titleOf(job, check)],
    // What Dobby can do about it is what *Go on* does. What only a person can do has to be said.
    does: act === "" || /\btell Dobby\b/i.test(act) ? text : `${text} ${act}`,
    may_leave: check?.status === "failed" || check?.status === "could_not_run",
    clause_ids: line === null ? [] : [line],
    covers: check ? [check.id, ...also].map((id) => `check:${id}`) : [],
  };
}

function checksLeft(job: JobDetail, unmade: readonly Check[]): StillToDo {
  return {
    ...nowhere,
    id: "unmade",
    names: [...new Set(unmade.map((check) => titleOf(job, check)))],
    does: unmade.every(({ status }) => status === "stale") ? "Check it again. Something has changed since." : "Make the checks that are left.",
    unchecked: true,
    clause_ids: unmade.flatMap(({ clause_id: line }) => line ?? []),
    covers: unmade.map(({ id }) => `check:${id}`),
  };
}

const titleOf = ({ deliverables }: JobDetail, check: Check | undefined): string =>
  (deliverables.find(({ id }) => id === check?.deliverable_id) ?? deliverables[0])?.title ?? "the result";

/** What each side of a disagreement says. */
const saysWho = ({ sources, deliverables }: JobDetail, { positions, effect }: Conflict): string[] => [
  ...positions.map(({ value, note, source_id: source, deliverable_id: file }) => {
    const origin = sources.find(({ id }) => id === source)?.title ?? deliverables.find(({ id }) => id === file)?.title;
    return [origin ? `${origin}: ${value}` : value, note].filter(Boolean).join(". ");
  }),
  ...(effect ? [effect] : []),
];

/** What the result rests on and nobody has confirmed, where no line of the brief says it in the same words. */
function guessesOf({ brief, mode }: JobDetail, { guesses }: Outcome): LookAt[] {
  const isInLine = ({ clause_id: id, text }: Outcome["guesses"][number]) =>
    brief.clauses.some((clause) => clause.id === id && clause.active && isGuess(clause) && phrase(clause.text.trim()) === phrase(text.trim()));
  // A short answer is shown without its brief.
  return guesses.filter((guess) => mode === "direct" || !isInLine(guess)).map(({ ref, text, why }) => lookAt({ head: `Dobby assumed: ${text}`, short: why, covers: [`why:${ref}`] }));
}

/** Whether a statement stands in a text, where what is wrong with it can stand under it. */
export const isInText = ({ deliverables }: Pick<JobDetail, "deliverables">, { deliverable_ids: ids }: Pick<Claim, "deliverable_ids">): boolean =>
  deliverables.some((file) => isText(file) && (ids.length === 0 || ids.includes(file.id)));

/** Statements in doubt stand under their words, and here where the file has none to stand under. */
function doubtsOf(job: JobDetail): LookAt[] {
  return job.claims
    .filter((claim) => speaks(claim) !== "" && !isInText(job, claim))
    .map((claim) => lookAt({ head: claim.text, short: speaks(claim), covers: [`claim:${claim.number}`] }));
}

/** What was put before a person and never decided, or may have gone out. */
function actionsOf({ actions }: JobDetail): Digest["asks"] {
  const ask = { look_for: "", run: "", answers: [], only_they_have_it: false, spots: [], passages: [], clause_ids: [], may_answer: [], given: null };
  return actions.flatMap((action): Digest["asks"] => {
    const covers = [`action:${action.id}`];
    if (action.status === "proposed") return [{ ...ask, id: covers[0]!, text: askWords(action), covers }];
    if (action.status !== "unknown") return [];
    return [
      {
        ...ask,
        id: covers[0]!,
        text: arrivedWords(action),
        look_for: [`${phrase(action.title)}.`, action.receipt || action.reason].filter(Boolean).join(" "),
        answers: [...itHappened],
        covers,
      },
    ];
  });
}

const STAMPED = new Set(["Complete", "Stopped before it was finished"]);

/** The headline of a result that nobody can read off its first lines: a repaired file, a workbook, a page. */
function cameOf({ deliverables }: JobDetail, { status, headline, said, gaps }: Outcome): string {
  if (said && deliverables.some(({ repairs }) => repairs)) return /^.+?[.!?](?=\s|$)/s.exec(said)?.[0] ?? said;
  const saysItself = deliverables.length === 1 && deliverables[0]!.media_type === "text/markdown" && status === "complete";
  const isGap = gaps.some(({ text }) => text !== "" && headline.startsWith(phrase(text)));
  return status === "partial" || saysItself || isGap || STAMPED.has(headline) ? "" : headline;
}
