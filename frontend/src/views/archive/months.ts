import type { JobCard } from "@/api/contract";

const monthFormat = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });

/** When it ended, or else when it was last touched. */
export const endedAt = (job: JobCard): string => job.finished_at ?? job.updated_at;

/** Keeps the order of the list and starts a group whenever the month changes. */
export function byMonth(jobs: readonly JobCard[]): { month: string; jobs: JobCard[] }[] {
  const groups = new Map<string, JobCard[]>();
  for (const job of jobs) {
    const month = monthFormat.format(new Date(endedAt(job)));
    groups.set(month, [...(groups.get(month) ?? []), job]);
  }
  return [...groups].map(([month, those]) => ({ month, jobs: those }));
}
