import type { JobDetail, Strand } from "@/api/contract";

export const isAtWork = ({ status }: Pick<Strand, "status">): boolean => status === "running" || status === "waiting";

/** Those of this round. What earlier ones found is in the work since. */
export const assistantsOf = ({ strands, round }: Pick<JobDetail, "strands" | "round">): Strand[] =>
  strands.filter((strand) => strand.role === "assistant" && strand.round === round);

/** The one assistant at work that these words name: "Birch should read the French page too." */
export function namedIn(words: string, assistants: readonly Strand[]): Strand | undefined {
  const named = assistants.filter((each) => isAtWork(each) && holds(words, each.title));
  return named.length === 1 ? named[0] : undefined;
}

function holds(words: string, title: string): boolean {
  const [said, name] = [words.toLowerCase(), title.toLowerCase()];
  if (name === "") return false;
  for (let at = said.indexOf(name); at !== -1; at = said.indexOf(name, at + 1)) {
    if (!/[\p{L}\p{N}]/u.test(`${said[at - 1] ?? " "}${said[at + name.length] ?? " "}`)) return true;
  }
  return false;
}
