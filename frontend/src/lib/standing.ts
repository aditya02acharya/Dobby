import type { Limits, LimitsInput, NotifyWhen, Person, StandingWork, StandingWrite, TriggerInput } from "@/api/contract";
import { duration, day } from "./time";
import { formatMoney } from "./money";
import { list, notifyWords } from "./words";

/** When standing work runs, who hears of it and when it ends. The rest is a brief like any other. */
export interface Plan {
  title: string;
  trigger: TriggerInput;
  notify: NotifyWhen;
  recipients: string[];
  run_if_missed: boolean;
  ends_at: string | null;
  max_runs: number | null;
}

export function firstPlan(timezone: string): Plan {
  return {
    title: "",
    trigger: { kind: "cron", cron: "0 9 * * 1-5", timezone },
    notify: "on_change",
    recipients: [],
    run_if_missed: true,
    ends_at: null,
    max_runs: null,
  };
}

/**
 * The limits somebody set. The server fills the rest in with "no limit", and sending those back
 * would turn each of them into a decision nobody made.
 */
export function statedLimits(limits: Limits): LimitsInput {
  const unstated: Limits = {
    budget_usd: null,
    budget_firm: true,
    deadline_at: null,
    working_minutes: null,
    source_mode: "open",
    as_of: null,
    freshness_days: null,
    allowed_domains: [],
    blocked_domains: [],
    permissions: {},
    allowed_models: [],
    model_locked: false,
    allow_unknown_price: false,
    require_no_training: true,
  };
  const differs = ([field, value]: [string, unknown]) => JSON.stringify(value) !== JSON.stringify(unstated[field as keyof Limits]);
  return Object.fromEntries(Object.entries(limits).filter(differs));
}

/** The description of standing work, as the server wants it back. */
export function writeOf(work: StandingWork): StandingWrite {
  const { title, request, model, notify, recipients, run_if_missed, ends_at, max_runs, active } = work;
  const { hook_path: _, ...trigger } = work.trigger;
  return { title, request, trigger, limits: statedLimits(work.limits), model, notify, recipients, run_if_missed, ends_at, max_runs, active };
}

/** Whoever is named hears of it, or else the person who set it up. */
export function toldWords(recipients: readonly string[], people: readonly Person[], me: Person | null): string {
  if (recipients.length === 0) return "you";
  const names = recipients.map((id) => (id === me?.id ? "you" : (people.find((each) => each.id === id)?.name ?? "someone who has left")));
  return list(names.toSorted((a, b) => Number(b === "you") - Number(a === "you")));
}

/** "You, only when something changes" */
export function tellsWords(work: Pick<StandingWork, "recipients" | "notify">, people: readonly Person[], me: Person | null): string {
  const told = toldWords(work.recipients, people, me);
  return `${told.charAt(0).toUpperCase()}${told.slice(1)}, ${notifyWords[work.notify]}`;
}

export function endWords(work: Pick<StandingWork, "ends_at" | "max_runs">): string {
  const ends = [work.ends_at && `on ${day(work.ends_at)}`, work.max_runs !== null && `after ${work.max_runs} ${work.max_runs === 1 ? "run" : "runs"}`];
  const words = ends.filter(Boolean).join(" or ");
  return words ? `${words.charAt(0).toUpperCase()}${words.slice(1)}` : "When you stop it";
}

/** "Up to $1.00 and 20 min a run" */
export function costWords(limits: Pick<Limits, "budget_usd" | "working_minutes">, defaults: Limits): string {
  const money = limits.budget_usd ?? defaults.budget_usd;
  const minutes = limits.working_minutes ?? defaults.working_minutes;
  const most = [money !== null && formatMoney(money), minutes !== null && duration(minutes * 60)].filter(Boolean);
  return most.length > 0 ? `Up to ${most.join(" and ")} a run` : "No limit for a run";
}
