import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import type { JobCard, Person } from "@/api/contract";
import type { ArchiveSearch } from "@/app/search";
import { Stamp } from "@/components/Stamp";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import { kindWords, list } from "@/lib/words";
import styles from "./ArchiveView.module.css";
import type { Entry } from "./months";
import { endedAt } from "./months";

export function PastJob({ job, me }: { job: JobCard; me: Person | null }) {
  const kinds = [...new Set(job.deliverable_kinds)].map((kind) => kindWords[kind]);
  return (
    <Row job={job}>
      Ended <When at={endedAt(job)} as="afterVerb" />. {kinds.length > 0 ? `${list(kinds)},` : "It cost"} {formatMoney(job.spent_usd)}.
      {job.requested_by !== me?.name && ` Asked by ${job.requested_by}.`}
    </Row>
  );
}

export interface PastRunsProps {
  runs: Entry;
  search: ArchiveSearch;
  /** False while earlier runs of the same month may not have been read. */
  counted: boolean;
}

/** All runs of one standing work in a month. The latest speaks for them, and trouble with others is said. */
export function PastRuns({ runs, search, counted }: PastRunsProps) {
  const [latest, ...earlier] = runs;
  const unfinished = earlier.filter(({ status }) => status !== "complete").length;
  return (
    <Row job={latest}>
      The last one ended <When at={endedAt(latest)} as="afterVerb" />.{" "}
      {unfinished > 0 && `${count(unfinished, "earlier run")} did not end complete. `}
      <Link to="/archive" search={{ ...search, standing: latest.standing_id! }}>
        {counted ? count(runs.length, "run") : "All its runs"}
      </Link>
    </Row>
  );
}

function Row({ job, children }: { job: JobCard; children: ReactNode }) {
  return (
    <li className={styles.job}>
      <h3>
        <Link to="/jobs/$id" params={{ id: job.id }}>
          {job.title}
        </Link>
      </h3>
      {job.status !== "complete" && (
        <span className={styles.stamp}>
          <Stamp job={job} size="small" />
        </span>
      )}
      <p>{job.headline || job.activity}</p>
      <p className={styles.facts}>{children}</p>
    </li>
  );
}
