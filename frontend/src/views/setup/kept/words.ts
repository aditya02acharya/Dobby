import type { Kept } from "@/api/contract";
import { day } from "@/lib/time";
import { kindWords, list } from "@/lib/words";

const LONG = 90 * 24 * 60 * 60 * 1000;

/** Nothing for a sentence about every result, which most are. */
export function forWords({ about, kinds }: Pick<Kept, "about" | "kinds">): string {
  const only = kinds.length > 0 && `Only for: ${list(kinds.map((kind) => kindWords[kind]))}.`;
  return [only, about === "method" && "About how Dobby works."].filter(Boolean).join(" ");
}

/** Worth saying only when it may be time to forget it. */
export function unusedWords({ last_used_at: used, created_at: created }: Pick<Kept, "last_used_at" | "created_at">, now: number): string | null {
  if (now - Date.parse(used ?? created) < LONG) return null;
  return used === null ? `No job has used it since it was written on ${day(created, now)}.` : `No job has used it since ${day(used, now)}.`;
}
