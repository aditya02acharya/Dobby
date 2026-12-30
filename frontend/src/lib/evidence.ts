import type { Claim, Evidence, Located, Support } from "@/api/contract";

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

export const locatedWords: Record<Located, string> = {
  exact: "Exact",
  normalised: "Exact, apart from spacing or punctuation",
  near: "Near match only",
  not_found: "Not found in the source",
};

export const supportWords: Record<Support, string> = {
  not_judged: "Not judged yet",
  supported: "Yes",
  partial: "Only in part",
  overstated: "Overstated",
  insufficient: "Not enough to say",
  contradicted: "Contradicted",
  error: "Could not be judged",
};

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

export function claimWords(claim: Pick<Claim, "evidence" | "kind">): string {
  if (claim.evidence.length > 0) {
    const standing = claimStanding(claim);
    const telling = claim.evidence.find((passage) => passageStanding(passage) === standing);
    return passageWords(telling ?? claim.evidence[0]!);
  }
  const own: Record<Claim["kind"], string> = {
    finding: "No passage attached",
    estimate: "An estimate, with no source",
    interpretation: "Dobby’s own conclusion",
    calculation: "Worked out from other figures",
    unknown: "Not known",
  };
  return own[claim.kind];
}
