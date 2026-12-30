import type { Claim, Evidence, Support } from "@/api/contract";

/**
 * How a claim stands, worst news first. Decides how its underline is drawn:
 * sound is solid, unjudged is dashed, partial is dotted and wrong is a red wave.
 * `own` has no passage behind it by nature: a conclusion, a calculation or something unknown.
 */
export type Standing = "sound" | "unjudged" | "partial" | "wrong" | "own";

/** Judges one passage. The two questions stay separate: is it in the source, does it support the claim? */
export function passageStanding({ located, support }: Pick<Evidence, "located" | "support">): Standing {
  if (located === "not_found" || support === "contradicted" || support === "overstated") return "wrong";
  if (support === "not_judged" || support === "error") return "unjudged";
  if (support === "supported" && located !== "near") return "sound";
  return "partial";
}

export function claimStanding(claim: Pick<Claim, "evidence">): Standing {
  if (claim.evidence.length === 0) return "own";
  if (claim.evidence.some((passage) => passage.support === "contradicted")) return "wrong";
  const standings = new Set(claim.evidence.map(passageStanding));
  // One passage that fully supports the claim is enough, unless another contradicts it.
  for (const standing of ["sound", "wrong", "partial"] as const) if (standings.has(standing)) return standing;
  return "unjudged";
}

/** One line for a note: "Located, and supports the claim". */
export function passageWords({ located, support }: Pick<Evidence, "located" | "support">): string {
  if (located === "not_found") return "Not found in the source";
  const where = located === "near" ? "Near match only" : "Located";
  const verdict: Record<Support, string> = {
    not_judged: "support not judged yet",
    supported: "and supports the claim",
    partial: "but supports only part of the claim",
    overstated: "but the claim overstates it",
    insufficient: "but does not show the claim",
    contradicted: "and contradicts the claim",
    error: "but support could not be judged",
  };
  return `${where}, ${verdict[support]}`;
}
