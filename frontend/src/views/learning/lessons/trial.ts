import type { Trial } from "@/api/contract";
import { count } from "@/lib/time";

const CONCLUSIONS: Record<string, string> = {
  better: "It did better",
  worse: "It did worse",
  "insufficient evidence": "Too little evidence",
};

export function conclusionWords({ status, conclusion }: Pick<Trial, "status" | "conclusion">): string {
  if (status === "running") return "It is being tried";
  if (status === "failed") return "The trial stopped";
  return CONCLUSIONS[conclusion] ?? conclusion;
}

/** How far a trial has come. One from before the number of tasks was recorded has none. */
export function progressWords({ cases, planned, better, worse }: Pick<Trial, "cases" | "planned" | "better" | "worse">): string {
  if (cases === 0) return planned > 0 ? `None of its ${planned} tasks is done yet.` : "It has not finished a task yet.";
  const done = planned > 0 ? `${cases} of ${planned} tasks` : count(cases, "task");
  return `${done} done, ${better} better and ${worse} worse.`;
}

/** Another trial can settle something only while the last one has not. */
export const worthTrying = (trial: Trial | null): boolean =>
  trial === null || trial.status === "failed" || (trial.status === "done" && trial.conclusion === "insufficient evidence");
