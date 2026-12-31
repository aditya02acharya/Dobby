import type { Claim, Evidence, Support } from "@/api/contract";
import { claimStanding, passageStanding } from "./evidence";

const bySupport: Record<Support, string> = {
  supported: "",
  partial: "The source supports only part of this.",
  overstated: "This says more than its source.",
  insufficient: "The source does not show this.",
  contradicted: "The source contradicts this.",
  not_judged: "Nobody has judged this yet.",
  error: "This could not be judged.",
};

/**
 * What a reader has to know about a statement before relying on it, or nothing when it is as it
 * should be. The text, the margin and the bar of a phone all ask here, so silence means one thing.
 */
export function speaks(claim: Pick<Claim, "kind" | "evidence" | "working" | "inputs" | "warnings">): string {
  if (claim.evidence.length === 0) return own(claim);
  if (claimStanding(claim) === "sound") return "";
  const telling = tellingPassage(claim);
  if (telling?.located === "not_found") return "The quoted words are not in the source.";
  if (telling?.warnings.some((each) => /^(Date|Number) differs/.test(each))) return "The source gives another date or figure.";
  if (telling?.support === "supported") return "The source has this in other words only.";
  return bySupport[telling?.support ?? "not_judged"];
}

/** The passage that decides how a statement stands. */
export function tellingPassage(claim: Pick<Claim, "evidence">): Evidence | undefined {
  const standing = claimStanding(claim);
  return claim.evidence.find((each) => each.support === "contradicted") ?? claim.evidence.find((each) => passageStanding(each) === standing);
}

/** A statement without a passage behind it: worked out, concluded, estimated or unknown. */
function own({ kind, working, inputs, warnings }: Pick<Claim, "kind" | "working" | "inputs" | "warnings">): string {
  switch (kind) {
    case "calculation":
      if (warnings.some((each) => each.startsWith("The working does not add up"))) return "The working does not add up.";
      // The five of "over five years" is in no source. Whether such a figure is right, a check asks.
      if (warnings.some((each) => !each.startsWith("Not in the inputs"))) return "The working gives something else.";
      return working ? "" : "No working was recorded.";
    case "interpretation":
      return inputs.length > 0 ? "" : "Dobby concluded this. Nothing here shows it.";
    case "estimate":
      return "An estimate. No source gives it.";
    case "unknown":
      return "Dobby found nothing that settles this.";
    case "finding":
      return "Nothing here shows this.";
  }
}
