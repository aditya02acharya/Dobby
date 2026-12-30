import type { Desk } from "@/api/contract";
import { formatMoney } from "@/lib/money";
import { numberWord } from "@/lib/words";

/** What needs the person, in one sentence. */
export function headline({ attention }: Pick<Desk, "attention">): string {
  if (attention.length === 0) return "Nothing needs you.";
  return attention.length === 1 ? "One thing needs you." : `${numberWord(attention.length)} things need you.`;
}

const WORTH_SAYING = 0.8;

/** "$96.00 of $120.00 spent today." Empty while most of the day's money is left. */
export function daySpend({ day_spent_usd: spent, day_limit_usd: limit }: Pick<Desk, "day_spent_usd" | "day_limit_usd">): string {
  if (limit === null || Number(spent) < Number(limit) * WORTH_SAYING) return "";
  return `${formatMoney(spent)} of ${formatMoney(limit)} spent today.`;
}
