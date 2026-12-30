import type { JobCard } from "@/api/contract";

/** When each job was asked for whose title another one has as well. Nothing else tells them apart. */
export function sameTitles(jobs: readonly Pick<JobCard, "id" | "title" | "created_at">[]): ReadonlyMap<string, string> {
  const byTitle = Map.groupBy(jobs, ({ title }) => title);
  return new Map(jobs.filter(({ title }) => byTitle.get(title)!.length > 1).map((job) => [job.id, job.created_at]));
}
