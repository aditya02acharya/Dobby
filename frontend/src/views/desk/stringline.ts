import type { Change, JobCard, LaneSegment, LaneState } from "@/api/contract";
import { clock, day, past } from "@/lib/time";
import { list } from "@/lib/words";

// A stringline shows several works on one time axis, so that one that stands still can be seen
// among those that move. It is drawn from recorded events, and says nothing about what comes.

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
/** What happened longer ago is said in words. Drawing it would squeeze this morning into a corner. */
const LOOK_BACK = 12 * HOUR;
const STEPS = [15 * MINUTE, 30 * MINUTE, HOUR, 2 * HOUR, 3 * HOUR, 6 * HOUR];
/** Room for a job's words at the right of "now", and for a deadline that is near. */
const ROOM_AHEAD = 0.05;
const MOST_AHEAD = 0.5;

export interface Axis {
  from: number;
  until: number;
  now: number;
  ticks: { at: number; label: string }[];
}

export interface Stretch {
  state: LaneState;
  from: number;
  until: number;
  open: boolean;
}

const moment = (at: string) => new Date(at).getTime();
const endOf = (segment: LaneSegment, now: number) => (segment.end === null ? now : moment(segment.end));

type Lane = Pick<JobCard, "lane" | "deadline_at">;

/** `most` is how many times of day there is room to write. */
export function axisFor(jobs: readonly Lane[], now: number, most: number): Axis {
  const horizon = now - LOOK_BACK;
  const starts = jobs
    .flatMap((job) => job.lane)
    .filter((segment) => endOf(segment, now) > horizon)
    .map((segment) => Math.max(moment(segment.start), horizon));
  const first = Math.min(now - HOUR, ...starts);
  const span = now - first;
  const near = jobs
    .map((job) => (job.deadline_at === null ? 0 : moment(job.deadline_at)))
    .filter((deadline) => deadline > now && deadline <= now + span * MOST_AHEAD);
  const until = Math.max(now + span * ROOM_AHEAD, ...near.map((deadline) => deadline + span * 0.03));
  const step = STEPS.find((each) => (until - first) / each < most) ?? STEPS.at(-1)!;
  const from = floorTo(first, step);
  const ticks = [];
  for (let at = from; at < until; at += step) ticks.push({ at, label: clock(at) });
  return { from, until, now, ticks };
}

/** Down to a whole step on the reader's own clock, which need not be a whole hour from UTC. */
function floorTo(at: number, step: number): number {
  const offset = new Date(at).getTimezoneOffset() * MINUTE;
  return Math.floor((at - offset) / step) * step + offset;
}

/** By when they began, so that the lanes step down the page as the day went on. */
export function inOrder<T extends Pick<JobCard, "lane">>(jobs: readonly T[], axis: Axis): T[] {
  const begins = (job: T) => stretches(job.lane, axis)[0]?.from ?? Number.POSITIVE_INFINITY;
  // Infinity minus itself is no number, hence the comparison for two that have not begun.
  return jobs.toSorted((a, b) => (begins(a) === begins(b) ? 0 : begins(a) - begins(b)));
}

/** Percentage along the axis. */
export function place({ from, until }: Axis, at: number): number {
  return Math.min(100, Math.max(0, ((at - from) / (until - from)) * 100));
}

/** The parts of a lane that fall on the axis. */
export function stretches(lane: readonly LaneSegment[], axis: Axis): Stretch[] {
  return lane
    .filter((segment) => endOf(segment, axis.now) >= axis.from)
    .map((segment) => ({
      state: segment.state,
      from: Math.max(moment(segment.start), axis.from),
      until: endOf(segment, axis.now),
      open: segment.end === null,
    }));
}

/** The moments at which a job got somewhere, as far as the desk knows of them. */
export function milestonesOf(job: string, changes: readonly Change[], axis: Axis): { at: number; text: string }[] {
  return changes
    .filter((change) => change.job_id === job && change.kind === "milestone" && moment(change.at) >= axis.from)
    .map((change) => ({ at: moment(change.at), text: change.text }));
}

const NOW_WORDS: Record<LaneState, string> = {
  working: "working since",
  nothing_new: "nothing new since",
  waiting: "waiting since",
  paused: "paused at",
};

/** "waiting since 10:14", or null when it simply works or has not begun. */
export function standingStill(lane: readonly LaneSegment[], now: number): string | null {
  const last = lane.at(-1);
  if (!last || last.end !== null || last.state === "working") return null;
  return `${NOW_WORDS[last.state]} ${past(last.start, now)}`;
}

/** "since 29 December" for a job that began before the axis does. */
export function beganBefore(lane: readonly LaneSegment[], axis: Axis): string | null {
  const first = lane[0];
  return first && moment(first.start) < axis.from ? `since ${day(first.start, axis.now)}` : null;
}

const HISTORY_WORDS: Record<LaneState, string> = {
  working: "worked",
  nothing_new: "learnt nothing new",
  waiting: "waited for an answer",
  paused: "was paused",
};

/** The whole lane in a sentence, for those who read it instead of seeing it. */
export function laneWords(lane: readonly LaneSegment[], now: number): string {
  if (lane.length === 0) return "It has not begun.";
  const parts = lane.map((segment) => {
    const start = past(segment.start, now);
    return `${HISTORY_WORDS[segment.state]} from ${start} ${segment.end === null ? "until now" : `to ${clock(segment.end)}`}`;
  });
  return `It ${list(parts)}.`;
}
