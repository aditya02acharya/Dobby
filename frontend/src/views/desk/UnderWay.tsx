import { Link } from "@tanstack/react-router";
import type { JobCard } from "@/api/contract";
import { Section } from "@/components/Page";
import { When } from "@/components/When";
import { isToday } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { goesOn, nowWords } from "@/lib/words";
import styles from "./DeskView.module.css";

export interface UnderWayProps {
  jobs: readonly JobCard[];
  /** When Dobby itself stopped. Nothing here has moved since. */
  stoppedSince: string | null;
}

/** Every job that has not ended, with what it does now, and more only when there is something to say. */
export function UnderWay({ jobs, stoppedSince }: UnderWayProps) {
  if (jobs.length === 0) return null;
  return (
    <Section title="Under way">
      <ul>
        {jobs.map((job) => (
          <li key={job.id} className={styles.row}>
            <h3>
              <Link to="/jobs/$id" params={{ id: job.id }}>
                {job.title}
              </Link>
            </h3>
            <Doing job={job} stoppedSince={stoppedSince} />
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** What asks for a look stands in full strength, and the ordinary beside it does not. */
function Doing({ job, stoppedSince }: { job: JobCard; stoppedSince: string | null }) {
  const now = useNow();
  if (stoppedSince !== null && goesOn(job)) {
    return (
      <p>
        Stands still since <When at={stoppedSince} />.
      </p>
    );
  }
  const words = nowWords(job).replace(/[^.…!?]$/, "$&.");
  return (
    <p>
      {job.round > 1 && `Round ${job.round}. `}
      {job.nothing_new_since && (
        <>
          Nothing new since <When at={job.nothing_new_since} />.{" "}
        </>
      )}
      {job.deadline_at && isToday(job.deadline_at, now) && (
        <>
          Due <When at={job.deadline_at} as="future" />.{" "}
        </>
      )}
      {job.status === "paused" ? words : <span className="quiet">{words}</span>}
    </p>
  );
}
