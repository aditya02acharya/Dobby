import { Link } from "@tanstack/react-router";
import type { StandingWork } from "@/api/contract";
import { useJobs } from "@/api/jobs";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Stamp } from "@/components/Stamp";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import styles from "./WorkSheet.module.css";

const SHOWN = 5;

/** What earlier runs found. Each is an ordinary job. */
export function Runs({ work }: { work: StandingWork }) {
  const jobs = useJobs({ standing: work.id });
  return (
    <Section title={work.runs === 0 ? "Runs" : `${count(work.runs, "run")} so far`}>
      <Loaded query={jobs} reading="Reading its runs">
        {({ pages }) => {
          const runs = pages.flat();
          if (runs.length === 0) return <p className={styles.run}>{work.runs === 0 ? "It has not run yet." : "The jobs of its runs are no longer here."}</p>;
          return (
            <>
              <ul>
                {runs.slice(0, SHOWN).map((job) => (
                  <li key={job.id} className={styles.run}>
                    <Link to="/jobs/$id" params={{ id: job.id }}>
                      <When at={job.created_at} />
                    </Link>
                    {job.status !== "complete" && <Stamp job={job} size="small" />}
                    <p>{job.headline || job.activity}</p>
                    <span className={`${styles.cost} quiet small`}>{formatMoney(job.spent_usd)}</span>
                  </li>
                ))}
              </ul>
              {runs.length > SHOWN && (
                <p className={styles.run}>
                  <Link to="/archive" search={{ standing: work.id }}>
                    All its runs
                  </Link>
                </p>
              )}
            </>
          );
        }}
      </Loaded>
    </Section>
  );
}
