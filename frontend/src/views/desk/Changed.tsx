import { Link } from "@tanstack/react-router";
import { useEffect } from "react";
import type { Change, Desk, JobCard, Notice } from "@/api/contract";
import { useMarkDeskSeen } from "@/api/desk";
import { TextButton } from "@/components/Button";
import { Section } from "@/components/Page";
import { Problem } from "@/components/Said";
import { Stamp } from "@/components/Stamp";
import { When } from "@/components/When";
import { past } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import styles from "./DeskView.module.css";

type News = { at: string } & ({ change: Change } | { notice: Notice });

/** What happened while the person was away, newest first, until they say that they have seen it. */
export function Changed({ desk }: { desk: Desk }) {
  const now = useNow();
  const seen = useMarkDeskSeen();
  const notices = desk.notices.filter((each) => !each.read);
  const news: News[] = [
    ...desk.changes.map((change) => ({ at: change.at, change })),
    ...notices.map((notice) => ({ at: notice.at, notice })),
  ].toSorted((a, b) => b.at.localeCompare(a.at));

  // On the very first visit there is nothing to compare with, so the comparing begins now.
  const { mutate: markSeen } = seen;
  const firstVisit = desk.since === null;
  const { at } = desk;
  useEffect(() => {
    if (firstVisit) markSeen({ at, notices: [] });
  }, [firstVisit, at, markSeen]);

  if (news.length === 0) return null;
  return (
    <Section
      title={desk.since ? `Changed since ${past(desk.since, now)}` : "News"}
      aside={
        <TextButton className="small" disabled={seen.isPending} onClick={() => seen.mutate({ at, notices: notices.map((notice) => notice.id) })}>
          I have seen these
        </TextButton>
      }
    >
      <ul>
        {news.map((each) =>
          "change" in each ? (
            <ChangeItem key={`${each.change.job_id}-${each.at}-${each.change.text}`} change={each.change} job={desk.finished.find((job) => job.id === each.change.job_id)} />
          ) : (
            <NoticeItem key={each.notice.id} notice={each.notice} />
          ),
        )}
      </ul>
      {seen.error && <Problem error={seen.error} />}
    </Section>
  );
}

function ChangeItem({ change, job }: { change: Change; job: JobCard | undefined }) {
  return (
    <li className={styles.news}>
      <span className={styles.time}>
        <When at={change.at} />
      </span>
      <div>
        <h3>
          <Link to="/jobs/$id" params={{ id: change.job_id }}>
            {change.job_title}
          </Link>
        </h3>
        <p>{change.text}</p>
        {change.kind === "finished" && job && <Stamp job={job} size="small" />}
      </div>
    </li>
  );
}

function NoticeItem({ notice }: { notice: Notice }) {
  return (
    <li className={styles.news}>
      <span className={styles.time}>
        <When at={notice.at} />
      </span>
      <p>
        {notice.text}{" "}
        {notice.job_id !== null ? (
          <Link to="/jobs/$id" params={{ id: notice.job_id }}>
            Open the job
          </Link>
        ) : (
          notice.standing_id !== null && (
            <Link to="/standing" search={{ work: notice.standing_id }}>
              Open it
            </Link>
          )
        )}
      </p>
    </li>
  );
}

const FEW = 4;

/** The latest jobs that ended, apart from those that are news. */
export function Finished({ desk, className }: { desk: Desk; className?: string | undefined }) {
  const news = new Set(desk.changes.filter((change) => change.kind === "finished").map((change) => change.job_id));
  // Work that runs every morning would fill the list, so only its latest run is here.
  const latest = desk.finished.filter((job, index, all) => job.standing_id === null || all.findIndex((each) => each.standing_id === job.standing_id) === index);
  const jobs = latest.filter((job) => !news.has(job.id)).slice(0, FEW);
  if (jobs.length === 0) return null;
  return (
    <Section title="Finished earlier" className={className} aside={<Link className="small" to="/archive">All past jobs</Link>}>
      <ul>
        {jobs.map((job) => (
          <li key={job.id} className={styles.finished}>
            <h3>
              <Link to="/jobs/$id" params={{ id: job.id }}>
                {job.title}
              </Link>
            </h3>
            <p>{job.headline}</p>
            <span className="quiet small">{job.finished_at && <When at={job.finished_at} />}</span>
            <Stamp job={job} size="small" />
          </li>
        ))}
      </ul>
    </Section>
  );
}
