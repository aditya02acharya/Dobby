import type { Trial } from "@/api/contract";

const CONCLUSIONS: Record<string, string> = {
  better: "It did better in a trial",
  worse: "It did worse in a trial",
  "insufficient evidence": "The trial could not show a difference",
};

export function conclusionWords({ status, conclusion, planned }: Pick<Trial, "status" | "conclusion" | "planned">): string {
  if (status === "running") return "It is being tried";
  if (status === "failed") return "The trial stopped";
  if (planned === 0) return "It was not tried";
  return CONCLUSIONS[conclusion] ?? conclusion;
}

export const progressWords = ({ cases, planned }: Pick<Trial, "cases" | "planned">): string =>
  cases === 0 ? `None of its ${planned} small tasks is done yet.` : `${cases} of ${planned} small tasks are done, each with and without it.`;
