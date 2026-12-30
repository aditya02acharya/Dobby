import { Link } from "@tanstack/react-router";
import type { JobCard } from "@/api/contract";
import { Section } from "@/components/Page";
import { When } from "@/components/When";
import { nowWords } from "@/lib/words";
import styles from "./DeskView.module.css";

/** Every job that has not ended, with what it does now, and more only when there is something to say. */
export function UnderWay({ jobs }: { jobs: readonly JobCard[] }) {
  if (jobs.length === 0) return null;
  return (
    <Section title="Under way" className={styles.across}>
      <ul>
        {jobs.map((job) => (
          <li key={job.id} className={styles.row}>
            <h3>
              <Link to="/jobs/$id" params={{ id: job.id }}>
                {job.title}
              </Link>
            </h3>
            <p>
              {nowWords(job).replace(/[^.…!?]$/, "$&.")}
              {job.nothing_new_since && (
                <>
                  {" "}
                  Nothing new since <When at={job.nothing_new_since} />.
                </>
              )}
              {job.deadline_at && (
                <>
                  {" "}
                  Due <When at={job.deadline_at} as="future" />.
                </>
              )}
            </p>
          </li>
        ))}
      </ul>
    </Section>
  );
}
