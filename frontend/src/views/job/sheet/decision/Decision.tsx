import type { ReactNode } from "react";
import type { Choice } from "@/api/contract";
import { Frame } from "../../bench/Frame";
import { JobNeeds } from "../../JobNeeds";
import { useProof } from "../../proof";
import { spokenOf } from "../../why/Speaking";
import { DecisionSheet } from "./DecisionSheet";

/**
 * A choice in the middle, where the files are, with the source of any value beside it. The
 * outcome stands above the files: here it would say what the sheet says itself.
 */
export function Decision({ choice, bar, panel }: { choice: Choice; bar: ReactNode; panel: (content: ReactNode) => ReactNode }) {
  const { job } = useProof();
  const numbers = new Set(choice.options.flatMap(({ values }) => values.map(({ claim }) => claim)));
  const claims = job.claims.filter(({ number }) => numbers.has(number));
  return (
    <Frame shape="decision" bar={bar} spoken={{ ...spokenOf(job, claims), spelled: true }}>
      <JobNeeds />
      {panel(<DecisionSheet choice={choice} />)}
    </Frame>
  );
}
