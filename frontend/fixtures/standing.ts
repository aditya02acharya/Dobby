import type { StandingWork, Trigger } from "../src/api/contract.ts";
import { unsetLimits } from "./build.ts";
import { at } from "./clock.ts";

const trigger = (more: Partial<Trigger>): Trigger => ({
  kind: "cron",
  cron: "",
  timezone: "Europe/London",
  at: null,
  url: "",
  every_minutes: 60,
  hook_path: "",
  ...more,
});

function work(id: string, title: string, more: Partial<StandingWork>): StandingWork {
  return {
    id,
    title,
    request: title,
    trigger: trigger({}),
    limits: { ...unsetLimits, budget_usd: "1.00", working_minutes: 20 },
    model: null,
    notify: "on_change",
    recipients: [],
    run_if_missed: true,
    ends_at: null,
    max_runs: null,
    answers: [],
    runs: 0,
    active: true,
    end_reason: "",
    next_run_at: null,
    last_run_at: null,
    last_job_id: null,
    last_change: "",
    created_at: at("2026-11-02 09:00"),
    ...more,
  };
}

export const standing: StandingWork[] = [
  work("sw_tariff", "Electricity tariff watch", {
    request: "Tell me when the price of overnight electricity changes at our supplier.",
    trigger: trigger({ cron: "0 7 * * 1-5" }),
    ends_at: "2027-03-31T00:00:00Z",
    runs: 41,
    last_run_at: at("07:00"),
    next_run_at: "2026-12-31T07:00:00Z",
    last_change: "Nothing new.",
  }),
  work("sw_ridership", "Monday ridership note", {
    request: "One paragraph on last week’s ridership for the operations team.",
    trigger: trigger({ cron: "30 6 * * 1" }),
    notify: "always",
    recipients: ["pe_mara", "pe_tom"],
    runs: 12,
    last_run_at: at("2026-12-28 06:30"),
    next_run_at: "2027-01-04T06:30:00Z",
    last_job_id: "job_ridership_28",
    answers: [
      { question: "Do journeys made with a staff pass count?", answer: "No", by: "Mara Lindqvist", at: at("2026-12-14 08:12") },
      { question: "Which week is it compared with?", answer: "The week before, and the same week last year", by: "Tom Braddock", at: at("2026-12-07 09:40") },
    ],
    last_change: "ridership fell 34%, as it does every Christmas",
  }),
  work("sw_planning", "Planning notices near Ferrow Lane", {
    request: "Tell me about any planning notice within 500 metres of Ferrow Lane depot.",
    trigger: trigger({ kind: "page_change", url: "https://council.example/planning/notices", every_minutes: 180 }),
    notify: "always",
    ends_at: "2028-02-28T00:00:00Z",
    runs: 3,
    last_run_at: at("2026-12-11 14:20"),
    next_run_at: at("12:20"),
    last_job_id: "job_planning_11",
    last_change: "one notice",
  }),
  work("sw_handover", "Handover note after each defect report", {
    request: "Write a handover note for the mechanic when a defect report comes in.",
    trigger: trigger({ kind: "webhook", hook_path: "/api/hooks/hk_7Qm2" }),
    max_runs: 50,
    runs: 50,
    active: false,
    end_reason: "It has run 50 times, which is the most you allowed.",
    last_run_at: at("2026-12-19 16:44"),
  }),
];
