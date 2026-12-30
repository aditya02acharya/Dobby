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

/** What one line stands for: a job, or the runs of the same standing work, the latest first. */
export type Entry = [JobCard, ...JobCard[]];

/** The runs of one standing work are one entry, where its latest run is. Everything else keeps its place. */
export function runsTogether(jobs: readonly JobCard[]): Entry[] {
  const entries: Entry[] = [];
  const runs = new Map<string, Entry>();
  for (const job of jobs) {
    const earlier = job.standing_id === null ? undefined : runs.get(job.standing_id);
    if (earlier) {
      earlier.push(job);
      continue;
    }
    const entry: Entry = [job];
    entries.push(entry);
    if (job.standing_id !== null) runs.set(job.standing_id, entry);
  }
  return entries;
}
