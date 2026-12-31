import type { Claim, Guess, JobDetail, Why } from "@/api/contract";
import { speaks } from "@/lib/speaks";

/** What a statement would fall with. */
export interface Grounds {
  /** Those it follows from, with what is wrong with each. */
  statements: { claim: Claim; trouble: string }[];
  guesses: Guess[];
}

/** Every statement that these follow from, also through others, and these. */
export function withInputs(claims: readonly Claim[], these: readonly Claim[]): Claim[] {
  const numbered = new Map(claims.map((claim) => [claim.number, claim]));
  const found = new Set(these);
  for (const claim of found) for (const number of claim.inputs) if (numbered.has(number)) found.add(numbered.get(number)!);
  return [...found];
}

/** Nothing where it only repeats a source: then the passage says it. */
export function standsOn({ claims, guesses }: Pick<JobDetail, "claims" | "guesses">, claim: Claim): Grounds | null {
  const statements = claims
    .filter((each) => each !== claim && claim.inputs.includes(each.number))
    .map((input) => ({ claim: input, trouble: speaks(input) || (withInputs(claims, [input]).some((each) => speaks(each) !== "") ? "Something that this follows from is not certain." : "") }))
    // They are what would topple it.
    .toSorted((one, other) => Number(other.trouble !== "") - Number(one.trouble !== ""));
  const refs = new Set(withInputs(claims, [claim]).flatMap((each) => each.guesses));
  // One that somebody has confirmed is a guess no longer.
  const open = guesses.filter(({ ref }) => refs.has(ref));
  return statements.length + open.length > 0 ? { statements, guesses: open } : null;
}

/** The record without what the grounds above it show. */
export function besides(why: Why, { statements, guesses }: Grounds): Why {
  const shown = new Set([...statements.map(({ claim }) => `c${claim.number}`), ...guesses.map(({ ref }) => ref)]);
  return { ...why, rests_on: why.rests_on.filter(({ ref }) => !shown.has(ref)) };
}
