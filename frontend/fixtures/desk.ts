import type { Attention, Desk, JobCard, Memory, StandingWork } from "../src/api/contract.ts";
import type { JobFixture } from "./build.ts";
import { card } from "./build.ts";
import { at } from "./clock.ts";
import { decisionJobs } from "./jobs/decisions.ts";
import { depot } from "./jobs/depot.ts";
import { lease, partial } from "./jobs/finished.ts";
import { letters, stocktake, unconfirmed } from "./jobs/waiting.ts";
import { handbook } from "./jobs/working.ts";

const nothing = { question: null, action: null, suggested_limit_usd: null, detail: "" };

const attention: Attention[] = [
  {
    ...nothing,
    id: "at_letter",
    kind: "approval",
    job_id: letters.detail.id,
    job_title: letters.detail.title,
    text: "Send the clarification letter to Voltaro Charging?",
    detail: "You approved an earlier version yesterday. The reply date and the attachments have changed since, so that approval no longer counts.",
    blocking: true,
    since: at("10:36"),
    action: letters.detail.actions.at(-1)!,
  },
  {
    ...nothing,
    id: "at_window",
    kind: "question",
    job_id: depot.detail.id,
    job_title: "Depot charging options",
    text: "Is the charging window 9 hours, 21:30 to 06:30?",
    detail: "Dobby assumed so, and is carrying on. At 7.5 hours the option it recommends would no longer fit its grid connection.",
    blocking: false,
    since: at("09:14"),
    question: depot.detail.questions[0]!,
  },
  {
    ...nothing,
    id: "at_doors",
    kind: "unknown_action",
    job_id: unconfirmed.detail.id,
    job_title: unconfirmed.detail.title,
    text: "Did “Send the fire door summary to Kestrel Property” happen? It may or may not have.",
    detail: "The mail server dropped the connection at 09:41. It may or may not have gone, so Dobby has not sent it again.",
    blocking: true,
    since: at("09:41"),
    action: unconfirmed.detail.actions[0]!,
  },
  {
    ...nothing,
    id: "at_stock",
    kind: "limit",
    job_id: stocktake.detail.id,
    job_title: stocktake.detail.title,
    text: "It has reached a limit and waits for you.",
    detail: "The budget for this job is used up. Two of nine depots are still to be reconciled.",
    blocking: true,
    since: at("10:14"),
    suggested_limit_usd: "10.00",
  },
];

/** The kinds that a usual morning does not have. */
const rarer: Attention[] = [
  {
    ...nothing,
    id: "job_minutes:limit",
    kind: "limit",
    job_id: decisionJobs.minutes.detail.id,
    job_title: decisionJobs.minutes.detail.title,
    text: "It has reached a limit and waits for you.",
    detail: "The permitted working time is used up. Allow more, or finish with what there is now.",
    blocking: true,
    since: at("09:58"),
  },
  {
    ...nothing,
    id: "job_poster:model",
    kind: "model",
    job_id: decisionJobs.poster.detail.id,
    job_title: decisionJobs.poster.detail.title,
    text: "It needs your word before it goes on with another model.",
    detail: "Heron Large has not answered for ten minutes. Quarry 2 could go on, for about the same price.",
    blocking: true,
    since: at("10:19"),
  },
  {
    ...nothing,
    id: "qu_audience",
    kind: "question",
    job_id: decisionJobs.poster.detail.id,
    job_title: decisionJobs.poster.detail.title,
    text: "Should the poster name the drivers who won?",
    detail: "",
    blocking: false,
    since: at("10:02"),
    question: decisionJobs.poster.detail.questions[0]!,
  },
  {
    ...nothing,
    id: "tool:co_fleet:book_repair",
    kind: "tool_change",
    job_id: null,
    job_title: "",
    text: "The tool “book_repair” of Fleet records has changed.",
    detail: "Dobby has stopped using it. Compare what it says now with what you accepted.",
    blocking: false,
    since: at("08:12"),
  },
  {
    ...nothing,
    id: "me_offer",
    kind: "lesson",
    job_id: depot.detail.id,
    job_title: "Depot charging options",
    text: "When two letters from one sender disagree, look for the one that says it replaces the other.",
    detail: "It did better on unfamiliar tasks. Use it from now on?",
    blocking: false,
    since: at("2026-12-29 03:10"),
  },
];

const depotCard = { job_id: depot.detail.id, job_title: "Depot charging options" };

const hasEnded = ({ status }: JobCard) => ["complete", "partial", "blocked", "cancelled"].includes(status);

export interface DeskFacts {
  jobs: readonly JobFixture[];
  standing: StandingWork[];
  memories: readonly Memory[];
  seen: boolean;
  readNotices: readonly string[];
}

/** What is still undecided. Lessons and tools belong to no job that could have been answered. */
function undecided({ jobs, memories }: DeskFacts): Attention[] {
  const waiting = new Set(jobs.filter(({ detail }) => detail.needs > 0 || detail.status === "waiting").map(({ detail }) => detail.id));
  const rare = jobs.some(({ detail }) => detail.id === decisionJobs.poster.detail.id);
  return [...attention, ...(rare ? rarer : [])]
    .filter((item) => {
      if (item.kind === "tool_change") return true;
      if (item.kind === "lesson") return memories.find((each) => each.id === item.id)?.status === "candidate";
      if (item.question && jobs.some(({ detail }) => detail.questions.some((each) => each.id === item.id && each.answer !== null))) return false;
      return item.job_id !== null && waiting.has(item.job_id);
    })
    .toSorted((a, b) => Number(b.blocking) - Number(a.blocking) || a.since.localeCompare(b.since));
}

/** The desk of a day in the middle of things. Lists of jobs come from the jobs themselves. */
export function deskOf({ jobs, seen, standing, memories, readNotices }: DeskFacts): Desk {
  const cards = jobs.map(({ detail }) => card(detail));
  const running = cards.filter((each) => !hasEnded(each));
  return {
    at: at("10:40"),
    attention: undecided({ jobs, seen, standing, memories, readNotices }),
    changes: seen
      ? []
      : [
          { ...depotCard, text: "Ten-year costs are worked out: managed overnight charging is lowest at £7.42m.", kind: "milestone", at: at("10:21") },
          { job_id: handbook.detail.id, job_title: handbook.detail.title, text: "All 48 pages are rewritten. The checks have begun.", kind: "milestone", at: at("10:02") },
          { ...depotCard, text: "Dobby used the 18 December connection offer, which replaces the one from 2 November.", kind: "decision", at: at("09:48") },
          { job_id: partial.detail.id, job_title: partial.detail.title, text: partial.detail.headline, kind: "finished", at: at("09:31") },
          { job_id: lease.detail.id, job_title: lease.detail.title, text: lease.detail.headline, kind: "finished", at: at("09:06") },
        ],
    since: seen ? at("10:40") : at("09:05"),
    running,
    finished: cards.filter(hasEnded).slice(0, 10),
    standing,
    notices: [{ id: "no_tariff", job_id: null, standing_id: "sw_tariff", text: "Electricity tariff watch ran at 07:00 and found no change.", at: at("07:01"), read: readNotices.includes("no_tariff") }],
    day_spent_usd: "18.42",
    day_limit_usd: "120.00",
    typical: { jobs: 23, median_usd: "2.10", high_usd: "6.80", median_minutes: 38 },
    ready: true,
    demo: false,
  };
}

/** Nothing has ever happened here. `ready` is false until a gateway and a model are set up. */
export const emptyDesk: Desk = {
  at: at("10:40"),
  attention: [],
  changes: [],
  since: null,
  running: [],
  finished: [],
  standing: [],
  notices: [],
  day_spent_usd: "0",
  day_limit_usd: null,
  typical: null,
  ready: false,
  demo: false,
};
