import type { Desk } from "@/api/contract";
import { formatMoney } from "@/lib/money";
import { numberWord } from "@/lib/words";

/** The state of everything in a sentence or two. */
export function headline({ attention, running }: Pick<Desk, "attention" | "running">): string {
  if (attention.length === 0) {
    if (running.length === 0) return "Nothing needs you.";
    return `Nothing needs you. ${running.length === 1 ? "One job is" : `${numberWord(running.length)} jobs are`} under way.`;
  }
  const things = attention.length === 1 ? "One thing needs you." : `${numberWord(attention.length)} things need you.`;
  const blocking = attention.filter((item) => item.blocking).length;
  if (blocking === 0) return `${things} Work goes on meanwhile.`;
  if (blocking === attention.length) return `${things} Work has stopped until you decide.`;
  return `${things} ${blocking === 1 ? "One is" : `${numberWord(blocking)} are`} holding up work.`;
}

/** "$18.42 spent today, of at most $120.00." */
export function daySpend({ day_spent_usd: spent, day_limit_usd: limit }: Pick<Desk, "day_spent_usd" | "day_limit_usd">): string {
  if (limit === null) return Number(spent) === 0 ? "Nothing spent today." : `${formatMoney(spent)} spent today.`;
  if (Number(spent) >= Number(limit)) return `Today’s ${formatMoney(limit)} is spent. Work goes on tomorrow.`;
  return `${Number(spent) === 0 ? "Nothing" : formatMoney(spent)} spent today, of at most ${formatMoney(limit)}.`;
}

