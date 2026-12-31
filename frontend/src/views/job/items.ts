import type { Attention } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useProof } from "./proof";

/** What the desk has about this job, the one that has waited longest first. */
export function useItems(): Attention[] {
  const { job } = useProof();
  return (useDesk().data?.attention ?? []).filter((item) => item.job_id === job.id);
}
