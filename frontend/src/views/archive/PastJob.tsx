import { Link } from "@tanstack/react-router";
import type { JobCard, Person } from "@/api/contract";
import { Stamp } from "@/components/Stamp";
import { formatMoney } from "@/lib/money";
import { fullMoment, pastAfterVerb } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { kindWords, list } from "@/lib/words";
import styles from "./ArchiveView.module.css";
import { endedAt } from "./months";

export function PastJob({ job, me }: { job: JobCard; me: Person | null }) {
  const now = useNow();
  const ended = endedAt(job);
  const kinds = [...new Set(job.deliverable_kinds)].map((kind) => kindWords[kind]);
  return (
    <li className={styles.job}>
      <h3 id={job.id}>
        <Link to="/jobs/$id" params={{ id: job.id }}>
          {job.title}
        </Link>
      </h3>
      <span className={styles.stamp}>
        <Stamp job={job} size="small" />
      </span>
      <p>{job.headline || job.activity}</p>
      <p className={styles.facts}>
        <time dateTime={ended} title={fullMoment(ended)}>{`Ended ${pastAfterVerb(ended, now)}`}</time>. {`${kinds.length > 0 ? `${list(kinds)},` : "It cost"} ${formatMoney(job.spent_usd)}. `}
        {job.requested_by !== me?.name && `Asked by ${job.requested_by}. `}
        {me?.role !== "viewer" && (
          <Link to="/new" search={{ from: job.id }} aria-describedby={job.id}>
            Start another like it
          </Link>
        )}
      </p>
    </li>
  );
}
