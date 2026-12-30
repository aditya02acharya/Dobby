import { Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import type { Desk } from "@/api/contract";
import { useMarkDeskSeen } from "@/api/desk";
import { Section } from "@/components/Page";
import { Stamp } from "@/components/Stamp";
import { When } from "@/components/When";
import styles from "./DeskView.module.css";

const FEW = 5;
/** Long enough to have looked at the page and not only passed it. */
const LOOKED_MS = 2_000;

/** The latest jobs that ended. Those this person has not seen yet stand out. */
export function Finished({ desk: { finished, at } }: { desk: Desk }) {
  // Work that runs every morning would fill the list, so only its latest run is here.
  const jobs = finished.filter((job, index, all) => job.standing_id === null || all.findIndex((each) => each.standing_id === job.standing_id) === index).slice(0, FEW);
  const hasNews = finished.some((job) => job.unread);
  const { mutate: markSeen } = useMarkDeskSeen();
  // The desk is read again every half minute, and what was new when it was opened stays so until it is left.
  const [news, setNews] = useState<ReadonlySet<string>>(new Set());
  const more = finished.filter((job) => job.unread && !news.has(job.id));
  if (more.length > 0) setNews(new Set([...news, ...more.map((job) => job.id)]));
  useEffect(() => {
    if (!hasNews) return;
    const timer = setTimeout(() => markSeen(at), LOOKED_MS);
    return () => clearTimeout(timer);
  }, [hasNews, at, markSeen]);
  if (jobs.length === 0) return null;
  return (
    <Section title="Finished">
      <ul>
        {jobs.map((job) => (
          <li key={job.id} className={styles.row} data-unread={news.has(job.id) || undefined}>
            <h3>
              <Link to="/jobs/$id" params={{ id: job.id }}>
                {news.has(job.id) && <span className="visually-hidden">New: </span>}
                {job.title}
              </Link>
            </h3>
            <p className="quiet">{job.headline}</p>
            <div className={styles.end}>
              {job.finished_at && (
                <span className="quiet small">
                  <When at={job.finished_at} as="day" />
                </span>
              )}
              {job.status !== "complete" && <Stamp job={job} size="small" />}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  );
}
