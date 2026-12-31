import type { Input, Reader } from "./inputs";
import type { Made, Round, Stage } from "./stages";

/** So many rounds stand on the page. The older ones are one line until somebody opens it. */
const MOST_ROUNDS = 5;
/** So many stages of a round stand each by itself. */
const MOST_STAGES = 5;
/** So many things of a kind stand in a stage: what went in, what was made, what was found. */
const MOST_OF_A_KIND = 4;

/** Neighbouring stages as one: every word of a person, everything that was read, the last state of each file, every finding once. */
export function merge(stages: readonly Stage[]): Stage {
  const [first] = stages;
  const last = stages.at(-1);
  if (!first || !last) throw new Error("There is no stage to merge.");
  if (first === last) return first;
  const all = stages.flatMap((each) => each.inputs);
  const read = all.filter((each) => each.kind === "read");
  const stuck = all.find((each) => each.kind === "stuck");
  const inputs: Input[] = all.filter((each) => each.kind !== "read" && (each.kind !== "stuck" || each === stuck));
  if (read[0]) inputs.splice(1, 0, { ...read[0], sources: read.flatMap((each) => each.sources), readers: joined(read.flatMap((each) => each.readers)) });
  const made: Made[] = [];
  for (const one of stages.flatMap((each) => each.made)) {
    const place = one.kind === "version" ? made.findIndex((each) => each.kind === "version" && each.deliverable === one.deliverable) : -1;
    const earlier = made[place];
    // Its changes are then those since the stage before all of these.
    if (one.kind === "version" && earlier?.kind === "version") made[place] = { ...one, first: earlier.first, before: earlier.before, by: earlier.by === one.by ? one.by : "" };
    else made.push(one);
  }
  const findings = stages.flatMap((each) => each.findings);
  // What passed is said of the last time that anything was checked.
  const { passed } = stages.findLast((each) => each.passed + each.notMade.length + each.findings.length > 0) ?? last;
  return {
    ...last,
    from: first.from,
    waits: stages.flatMap((each) => each.waits),
    inputs,
    made,
    findings: findings.filter(({ check }, index) => findings.findLastIndex((other) => other.check === check) === index),
    passed,
    notMade: stages.flatMap((each) => each.notMade),
    checked: 0,
  };
}

/** The stage that shows an entry, or else the one it falls into. */
export function stageAt(stages: readonly Stage[], at: number | undefined): Stage | undefined {
  if (at === undefined) return undefined;
  const shows = ({ inputs, made, findings }: Stage) =>
    [...inputs, ...made, ...findings].some(({ seq }) => seq === at) || inputs.some((each) => each.kind === "read" && each.readers.some(({ seq }) => seq === at));
  return stages.find(shows) ?? stages.find(({ from, to }) => at >= from && at <= to);
}

/** Somebody who read in several stages is one line. */
function joined(readers: readonly Reader[]): Reader[] {
  const byTitle = new Map<string, Reader>();
  for (const reader of readers) {
    const earlier = byTitle.get(reader.title);
    byTitle.set(reader.title, earlier ? { ...reader, seq: earlier.seq, sources: [...earlier.sources, ...reader.sources] } : reader);
  }
  return [...byTitle.values()];
}

export interface Drawn {
  round: Round;
  stages: { stage: Stage; folded: number }[];
  /** The whole round stands as one stage. */
  isFolded: boolean;
}

export interface Course {
  /** Rounds that are one line above the others. */
  older: Round[];
  parts: Drawn[];
}

/** What somebody has opened: rounds by number, long ones whose middle is told in full, and the older rounds. */
export interface Opened {
  rounds: ReadonlySet<number>;
  middles: ReadonlySet<number>;
  older: boolean;
}

/** A long round is its beginning, its end, and all between them as one. */
function gathered(stages: readonly Stage[]): (readonly Stage[])[] {
  return stages.length <= MOST_STAGES ? stages.map((stage) => [stage]) : [stages.slice(0, 1), stages.slice(1, -1), stages.slice(-1)];
}

/** What is in view of a long list: those that matter first, in their order. One more is shown rather than "1 more". */
export function few<T>(all: readonly T[], matters: (one: T) => boolean = () => false, most = MOST_OF_A_KIND): readonly T[] {
  if (all.length <= most + 1) return all;
  const chosen = new Set([...all.filter(matters), ...all.filter((each) => !matters(each))].slice(0, most));
  return all.filter((each) => chosen.has(each));
}

/** An ended round is one stage unless it is the newest or somebody opened it. */
export function drawn(rounds: readonly Round[], open: Opened): Course {
  const cut = open.older ? 0 : Math.max(0, rounds.length - MOST_ROUNDS);
  const parts = rounds.slice(cut).map((round): Drawn => {
    const { stages } = round;
    const isFolded = round !== rounds.at(-1) && !open.rounds.has(round.number);
    if (isFolded) return { round, isFolded, stages: [{ stage: merge(stages), folded: 0 }] };
    const groups = open.middles.has(round.number) ? stages.map((stage) => [stage]) : gathered(stages);
    return { round, isFolded, stages: groups.map((group) => ({ stage: merge(group), folded: group.length > 1 ? group.length : 0 })) };
  });
  return { older: rounds.slice(0, cut), parts };
}

/** One question, one version, nothing found and nobody waited for: there is no way to show, only a sentence to say. */
export function isPlain(rounds: readonly Round[]): boolean {
  const stages = rounds.flatMap((each) => each.stages);
  const [only] = stages;
  return stages.length === 1 && only !== undefined && rounds[0]?.ended?.status === "complete" && only.made.length === 1 && only.inputs.length === 1 && only.inputs[0]?.kind === "asked" && only.findings.length + only.notMade.length === 0;
}
