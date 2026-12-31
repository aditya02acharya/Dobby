import { createContext, use } from "react";
import type { CommandCreate, JobDetail, PlaceInput, RoundDetail } from "@/api/contract";
import type { JobPanel, JobSearch } from "@/app/search";

/** What an instruction is about: words the person selected, a line of the brief, or a place in a result. */
export interface About {
  passage?: string;
  deliverableId?: string;
  clauseId?: string;
  /** What was pointed at in a page, a program or a workbook. */
  places?: PlaceInput[];
  /** What the person would most likely say, for them to send or to change. */
  words?: string;
  /** The one assistant it is for. */
  strandId?: string;
  /** The next round starts from the result of this one. */
  fromRound?: number;
}

export interface ProofValue {
  /** Every part of the view is drawn from this one record: the job as it is, or as it was after `earlier`. */
  job: JobDetail;
  /** The round that is looked at, when it is not the newest. Nothing can be changed there. */
  earlier: RoundDetail | null;
  /** Of the job as it is, whichever round is looked at. */
  now: { mayAct: boolean; ended: boolean };
  /** What is selected and open. It lives in the address. */
  search: JobSearch;
  go: (patch: JobSearch) => void;
  open: (panel: JobPanel | undefined) => void;
  /** False for someone who may read this job and not change it. */
  mayAct: boolean;
  /** Complete, partial, blocked or stopped. Only a revision goes on from here. */
  ended: boolean;
  about: About | null;
  /** Opens the place to write an instruction, with what it is about. `{}` is the whole job. */
  instruct: (about: About | null) => void;
}

export const Proof = createContext<ProofValue | null>(null);

export function useProof(): ProofValue {
  const proof = use(Proof);
  if (!proof) throw new Error("This is only drawn inside a job");
  return proof;
}

/** Something for the job to do about words of its own. After it has ended, that is a revision. */
export const askForProof = (passage: string, deliverable: string | undefined, ended: boolean): CommandCreate => ({
  kind: ended ? "revise" : "steer",
  text: "Show the proof for this, or take it out.",
  passage,
  deliverable_id: deliverable ?? null,
  timing: "after_step",
});
