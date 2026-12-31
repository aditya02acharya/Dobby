import type { JobCard } from "@/api/contract";
import { jobStatusWords } from "@/lib/words";
import styles from "./Stamp.module.css";

const looks: Partial<Record<JobCard["status"], string | undefined>> = {
  complete: styles.complete,
  partial: styles.partial,
  blocked: styles.blocked,
  cancelled: styles.plain,
};

/** How a job came out, or what it waits for. It is a word and opens nothing. */
export function Stamp({ job, size = "usual" }: { job: Pick<JobCard, "status">; size?: "usual" | "small" }) {
  return <strong className={[styles.stamp, looks[job.status] ?? styles.open, size === "small" && styles.small].filter(Boolean).join(" ")}>{jobStatusWords[job.status]}</strong>;
}
