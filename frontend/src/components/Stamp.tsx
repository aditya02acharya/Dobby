import type { ComponentProps } from "react";
import type { Check, JobCard } from "@/api/contract";
import { openChecks } from "@/lib/checks";
import { count } from "@/lib/time";
import styles from "./Stamp.module.css";

export type StampSubject = Pick<JobCard, "status" | "gaps" | "failed_checks"> & {
  /** With the checks, an unfinished job also says how many are left. */
  checks?: readonly Pick<Check, "status" | "required">[];
};

/** The outcome in words, worst thing first: "Not finished: 1 failed, 5 to run". */
export function stampWords(job: StampSubject): string {
  switch (job.status) {
    case "complete":
      return "Complete";
    case "partial":
      return `Partial: ${count(job.gaps, "gap")}`;
    case "blocked":
      return job.gaps > 0 ? `Blocked: ${count(job.gaps, "gap")}` : "Blocked";
    case "cancelled":
      return "Stopped";
    default: {
      const open = openChecks(job.checks ?? []);
      const unable = open.filter((check) => check.status === "could_not_run").length;
      const failed = job.checks ? open.filter((check) => check.status === "failed").length : job.failed_checks;
      const left = open.length - failed - unable;
      const parts = [
        failed > 0 && `${failed} failed`,
        unable > 0 && `${unable} could not run`,
        left > 0 && `${left} to run`,
      ].filter(Boolean);
      return parts.length > 0 ? `Not finished: ${parts.join(", ")}` : "Not finished";
    }
  }
}

const looks: Partial<Record<JobCard["status"], string | undefined>> = {
  complete: styles.complete,
  partial: styles.partial,
  blocked: styles.blocked,
  cancelled: styles.plain,
};

type StampProps = { job: StampSubject; size?: "usual" | "small" };

/** What the server decided about a job, from its check records. */
export function Stamp({ job, size = "usual" }: StampProps) {
  return <strong className={stampClass(job, size)}>{stampWords(job)}</strong>;
}

/** The same stamp as something to press. Pass it to `Popover` as the trigger. */
export function StampButton({ job, size = "usual", ...rest }: StampProps & Omit<ComponentProps<"button">, "className">) {
  return (
    <button {...rest} type="button" className={`${stampClass(job, size)} ${styles.button}`}>
      {stampWords(job)}
    </button>
  );
}

function stampClass(job: StampSubject, size: "usual" | "small"): string {
  return [styles.stamp, looks[job.status] ?? styles.open, size === "small" && styles.small].filter(Boolean).join(" ");
}
