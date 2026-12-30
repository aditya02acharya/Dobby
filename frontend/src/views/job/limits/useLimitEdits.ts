import type { LimitsInput } from "@/api/contract";
import { useChangeLimits } from "@/api/jobs";
import { useProof } from "../proof";

/** Changing a limit of this job where it is printed. `null` goes back to the default. */
export function useLimitEdits() {
  const { job, mayAct, ended } = useProof();
  const change = useChangeLimits(job.id);
  return {
    editable: mayAct && !ended,
    error: change.error,
    set: (limits: LimitsInput) => change.mutate(limits),
  };
}
