import type { Memory } from "@/api/contract";
import { count, day } from "@/lib/time";

/** The words in `applies_to`, which the server compares with what a job makes and asks for. */
export const termsOf = (text: string): string[] => text.split(",").map((each) => each.trim()).filter(Boolean);

/** "For jobs that make or mention: slides, board paper." They are listed as written, because they are what the server looks for. */
export function appliesWords({ applies_to }: Pick<Memory, "applies_to">): string {
  const terms = termsOf(applies_to);
  return terms.length === 0 ? "For every job." : `For jobs that make or mention: ${terms.join(", ")}.`;
}

/** What went together. Only a trial says what caused it. */
export function usesWords({ uses, helped }: Pick<Memory, "uses" | "helped">): string {
  if (uses === 0) return "Not used yet.";
  if (uses === 1) return helped === 1 ? "Used in one job, which came out right." : "Used in one job, which has not come out right.";
  return `Used in ${count(uses, "job")}, and so far ${helped === 0 ? "none" : helped} of them came out right.`;
}

export function untilWords({ expires_at }: Pick<Memory, "expires_at">, now: number): string | null {
  if (expires_at === null) return null;
  return new Date(expires_at).getTime() > now ? `Until ${day(expires_at, now)}.` : `Ended on ${day(expires_at, now)}.`;
}
