import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { Change, JobCard } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { RequirementStrip } from "@/components/Patches";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { clock } from "@/lib/time";
import { sameTitles } from "@/lib/titles";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { nowWords } from "@/lib/words";
import type { Axis, Stretch } from "./stringline";
import { axisFor, beganBefore, inOrder, laneWords, milestonesOf, place, standingStill, stretches } from "./stringline";
import styles from "./Stringline.module.css";

export interface StringlineProps {
  jobs: readonly JobCard[];
  changes: readonly Change[];
}

/** Where the line lies in its lane. `--at` in the style sheet is the same, for the words under it. */
const LINE_AT = 25;

/** Every job under way on one time axis, so that the one that stands still can be seen among the others. */
export function Stringline({ jobs, changes }: StringlineProps) {
  const now = useNow();
  const [asTable, setAsTable] = useState(false);
  const isPhone = useIsPhone();
  const axis = axisFor(jobs, now, isPhone ? 5 : 8);
  const askedAt = sameTitles(jobs);
  // Percent of the line that a time of day needs, so that none is written over "now"
  const apart = isPhone ? 15 : 8;
  return (
    <>
      {asTable ? (
        <LaneTable jobs={inOrder(jobs, axis)} askedAt={askedAt} now={now} />
      ) : (
        <div className={styles.stringline}>
          <div className={styles.scale} aria-hidden="true">
            <div className={styles.hours}>
              {axis.ticks
                .filter(({ at }) => Math.abs(place(axis, at) - place(axis, now)) > apart)
                .map(({ at, label }) => (
                  <span key={at} data-last={place(axis, at) > 94 || undefined} style={{ left: `${place(axis, at)}%` }}>
                    {label}
                  </span>
                ))}
              <strong style={{ left: `${place(axis, now)}%` }}>{clock(now)}</strong>
            </div>
          </div>
          <ul>
            {inOrder(jobs, axis).map((job) => (
              <LaneRow key={job.id} job={job} askedAt={askedAt.get(job.id)} axis={axis} milestones={milestonesOf(job.id, changes, axis)} />
            ))}
          </ul>
        </div>
      )}
      <p className={styles.key}>
        {!asTable && (
          <span className="quiet">
            Solid while it works, thick while it learns nothing new, dotted while it waits for an answer, empty while paused. A tick
            is a milestone, a double line a deadline.
          </span>
        )}
        <TextButton onClick={() => setAsTable(!asTable)}>{asTable ? "Show it as lines" : "Read it as a table"}</TextButton>
      </p>
    </>
  );
}

/** Only beside a title that another job under way has as well. */
function Asked({ at }: { at: string | undefined }) {
  return (
    at && (
      <span className="quiet small">
        {" "}
        asked for <When at={at} as="afterVerb" />
      </span>
    )
  );
}

function LaneRow({ job, askedAt, axis, milestones }: { job: JobCard; askedAt: string | undefined; axis: Axis; milestones: { at: number; text: string }[] }) {
  return (
    <li className={styles.row} data-still={standingStill(job.lane, axis.now) !== null || undefined}>
      <div className={styles.what}>
        <h3>
          <Link to="/jobs/$id" params={{ id: job.id }}>
            {job.title}
          </Link>
          <Asked at={askedAt} />
        </h3>
        <p>{nowWords(job)}</p>
      </div>
      <Lane job={job} axis={axis} milestones={milestones} />
      <div className={styles.figures}>
        <RequirementStrip met={job.clauses_met} total={job.clauses_total} failedChecks={job.failed_checks} />
        <p>
          {job.limit_usd === null ? `${formatMoney(job.spent_usd)}, no limit` : `${formatMoney(job.spent_usd)} of ${formatMoney(job.limit_usd)}`}
          {job.deadline_at && (
            <>
              , due <When at={job.deadline_at} as="future" />
            </>
          )}
        </p>
      </div>
    </li>
  );
}

function Lane({ job, axis, milestones }: { job: JobCard; axis: Axis; milestones: { at: number; text: string }[] }) {
  const still = standingStill(job.lane, axis.now);
  const before = beganBefore(job.lane, axis);
  const deadline = job.deadline_at === null ? null : new Date(job.deadline_at).getTime();
  const x = (at: number) => `${place(axis, at)}%`;
  return (
    <div className={styles.lane}>
      <svg width="100%" height="100%" role="img" aria-label={laneWords(job.lane, axis.now)}>
        {axis.ticks.map(({ at }) => (
          <line key={at} className={styles.hour} x1={x(at)} x2={x(at)} y1="0" y2="100%" />
        ))}
        {stretches(job.lane, axis).map((stretch) => (
          <StretchLine key={stretch.from} stretch={stretch} x={x} />
        ))}
        {milestones.map(({ at, text }) => (
          <rect key={at} className={styles.milestone} x={x(at)} y={LINE_AT} width="2.5" height="13">
            <title>{text}</title>
          </rect>
        ))}
        {deadline !== null && deadline <= axis.until && (
          <g className={styles.deadline}>
            <line x1={x(deadline)} x2={x(deadline)} y1="0" y2="100%" />
            <line x1={x(deadline)} x2={x(deadline)} y1="0" y2="100%" />
          </g>
        )}
        <line className={styles.now} x1={x(axis.now)} x2={x(axis.now)} y1="0" y2="100%" />
      </svg>
      {before && <span className={styles.before}>{before}</span>}
      {(still ?? job.lane.length === 0) && (
        <span className={styles.still} style={{ right: `${100 - place(axis, axis.now)}%` }}>
          {still ?? "not begun"}
        </span>
      )}
    </div>
  );
}

function StretchLine({ stretch: { state, from, until }, x }: { stretch: Stretch; x: (at: number) => string }) {
  if (state === "paused") return null;
  return <line className={styles[state]} x1={x(from)} x2={x(until)} y1={LINE_AT} y2={LINE_AT} />;
}

function LaneTable({ jobs, askedAt, now }: { jobs: readonly JobCard[]; askedAt: ReadonlyMap<string, string>; now: number }) {
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th scope="col">Job</th>
          <th scope="col">What it did</th>
          <th scope="col">Now</th>
          <th scope="col">Spent</th>
          <th scope="col">Due</th>
        </tr>
      </thead>
      <tbody>
        {jobs.map((job) => (
          <tr key={job.id}>
            <th scope="row">
              <Link to="/jobs/$id" params={{ id: job.id }}>
                {job.title}
              </Link>
              <Asked at={askedAt.get(job.id)} />
            </th>
            <td data-label="What it did">{laneWords(job.lane, now)}</td>
            <td data-label="Now">{nowWords(job)}</td>
            <td data-label="Spent">{formatMoney(job.spent_usd)}</td>
            <td data-label="Due">{job.deadline_at ? <When at={job.deadline_at} as="future" /> : "No deadline"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
