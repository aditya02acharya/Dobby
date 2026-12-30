import { createContext, use } from "react";
import type { JobDetail } from "@/api/contract";
import type { JobPanel, JobSearch } from "@/app/search";

/** What an instruction is about: words the person selected, or a line of the brief. */
export interface About {
  passage?: string;
  deliverableId?: string;
  clauseId?: string;
}

export interface ProofValue {
  /** Every part of the view is drawn from this one record. */
  job: JobDetail;
  /** What is selected and open. It lives in the address. */
  search: JobSearch;
  go: (patch: JobSearch) => void;
  open: (panel: JobPanel | undefined) => void;
  /** False for someone who may read this job and not change it. */
  mayAct: boolean;
  /** Complete, partial, blocked or stopped. Only a revision goes on from here. */
  ended: boolean;
  about: About | null;
  /** Opens the place to write an instruction, with what it is about. */
  instruct: (about: About | null) => void;
}

export const Proof = createContext<ProofValue | null>(null);

export function useProof(): ProofValue {
  const proof = use(Proof);
  if (!proof) throw new Error("This is only drawn inside a job");
  return proof;
}
