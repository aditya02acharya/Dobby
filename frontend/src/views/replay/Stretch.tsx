import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import type { JobDetail } from "@/api/contract";
import { duration } from "@/lib/time";
import styles from "./Course.module.css";
import type { Wait } from "./stages";

const reasons: Record<string, string> = {
  question: "an answer",
  approval: "a decision",
  limit: "more money or time",
  day_limit: "the next day’s money",
  model: "a model that works",
};

const whatFor = ({ reason }: Wait) => reasons[reason] ?? "somebody";
const bare = (thing: string) => thing.replace(/^an? /, "");
const isPause = ({ reason }: Wait) => reason === "paused";
const length = ({ from, to }: Wait) => (to ? duration((Date.parse(to) - Date.parse(from)) / 1000) : "");

/** "waiting for your answer", or "paused by you". */
function What({ wait, me }: { wait: Wait; me: string | undefined }): ReactNode {
  if (isPause(wait)) return <>paused{wait.by && <> by {wait.by === me ? "you" : <bdi>{wait.by}</bdi>}</>}</>;
  if (!wait.by) return `waiting for ${whatFor(wait)}`;
  return <>waiting for {wait.by === me ? "your" : <><bdi>{wait.by}</bdi>’s</>} {bare(whatFor(wait))}</>;
}

/** The waits within several versions told as one. The line is not broken for them, since nobody sees where. */
export function WaitedInAll({ waits, me }: { waits: readonly Wait[]; me: string | undefined }) {
  if (waits.length === 0) return null;
  if (waits.length > 2) {
    const seconds = waits.reduce((sum, { from, to }) => sum + (Date.parse(to ?? from) - Date.parse(from)) / 1000, 0);
    return (
      <p className={styles.took}>
        {waits.some(isPause) ? "Stood still" : "Waited"} {waits.length} times, <b>{duration(seconds)}</b> in all
      </p>
    );
  }
  return (
    <p className={styles.took}>
      {waits.map((wait, index) => (
        <span key={wait.from}>
          {index > 0 && " and "}
          <b>{length(wait)}</b> <What wait={wait} me={me} />
        </span>
      ))}
    </p>
  );
}

/** Where the line of the work is broken off. Its words give the length, which no scale could. */
export function Waited({ wait, job, me, when }: { wait: Wait; job: JobDetail; me: string | undefined; when: (at: string) => string }) {
  if (wait.to) {
    return (
      <p className={styles.wait}>
        <b>{length(wait)}</b> <What wait={wait} me={me} />
      </p>
    );
  }
  const forWhat = whatFor(wait);
  // Who may decide is known only where the server says so.
  const mine = me !== undefined && (wait.reason === "question" ? job.may_answer : job.approvers).includes(me);
  return (
    <p className={styles.wait}>
      {isPause(wait) ? <><b>Paused</b>{wait.by && <> by {wait.by === me ? "you" : <bdi>{wait.by}</bdi>}</>}</> : <><b>Waiting</b> for {mine ? `your ${bare(forWhat)}` : forWhat}</>} since {when(wait.from)}.{" "}
      <Link to="/jobs/$id" params={{ id: job.id }}>
        Open the job
      </Link>
    </p>
  );
}
