import type { ComponentProps } from "react";
import type { JobCard } from "@/api/contract";
import styles from "./Stamp.module.css";

export type StampSubject = Pick<JobCard, "status">;

/** How a job came out, or that it has not. How many checks are left stands behind the stamp. */
const words: Record<JobCard["status"], string> = {
  queued: "Not finished",
  running: "Not finished",
  waiting: "Waiting for you",
  paused: "Not finished",
  complete: "Complete",
  partial: "Partial",
  blocked: "Blocked",
  cancelled: "Stopped",
};

const looks: Partial<Record<JobCard["status"], string | undefined>> = {
  complete: styles.complete,
  partial: styles.partial,
  blocked: styles.blocked,
  cancelled: styles.plain,
};

type StampProps = { job: StampSubject; size?: "usual" | "small" };

/** What the server decided about a job, from its check records. */
export function Stamp({ job, size = "usual" }: StampProps) {
  return <strong className={stampClass(job, size)}>{words[job.status]}</strong>;
}

/** The stamp with the checks behind it. Use it in a `Popover` as the trigger. */
export function StampButton({ job, size = "usual", ...rest }: StampProps & Omit<ComponentProps<"button">, "className">) {
  return (
    <button {...rest} type="button" className={`${stampClass(job, size)} ${styles.button}`}>
      {words[job.status]}
    </button>
  );
}

function stampClass(job: StampSubject, size: "usual" | "small"): string {
  return [styles.stamp, looks[job.status] ?? styles.open, size === "small" && styles.small].filter(Boolean).join(" ");
}
