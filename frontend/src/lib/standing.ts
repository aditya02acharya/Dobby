import type { Limits, LimitsInput, NotifyWhen, StandingWork, StandingWrite, TriggerInput } from "@/api/contract";
import { localZone } from "./zones";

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

export function firstPlan(timezone = localZone()): Plan {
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
