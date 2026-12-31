import type { JobSearch } from "@/app/search";

/** Nothing selected. */
export const nothing: JobSearch = { why: undefined, check: undefined, claim: undefined, clause: undefined };

/** What to select so that *Why* explains this one. */
export function targetOf(ref: string): JobSearch | null {
  if (ref === "") return null;
  const statement = /^c(\d+)$/.exec(ref);
  return statement ? { ...nothing, claim: Number(statement[1]) } : { ...nothing, why: ref };
}
