import type { Trial } from "@/api/contract";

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

/** Another trial can settle something only while the last one has not. */
export const worthTrying = (trial: Trial | null): boolean =>
  trial === null || trial.status === "failed" || (trial.status === "done" && trial.conclusion === "insufficient evidence");
