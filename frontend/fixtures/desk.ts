import type { Attention, Desk, JobCard } from "../src/api/contract.ts";
import type { JobFixture } from "./build.ts";
import { card } from "./build.ts";
import { at } from "./clock.ts";
import { decisionJobs } from "./jobs/decisions.ts";
import { depot } from "./jobs/depot.ts";
import { letters, stocktake, unconfirmed } from "./jobs/waiting.ts";

const nothing = { question: null, action: null, suggested_limit_usd: null, detail: "", may_answer: true };

const attention: Attention[] = [
  {
    ...nothing,
    id: "at_letter",
    kind: "approval",
    job_id: letters.detail.id,
    job_title: letters.detail.title,
    text: "Send the clarification letter to Voltaro Charging?",
    detail: "You approved an earlier version yesterday. The reply date and the attachments have changed since, so that approval no longer counts.",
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
    since: at("09:41"),
    action: unconfirmed.detail.actions[0]!,
  },
  {
    ...nothing,
    id: "at_stock",
    kind: "limit",
    job_id: stocktake.detail.id,
    job_title: stocktake.detail.title,
    text: "Give it more, or let it finish?",
    detail: "The budget for this job is used up. Two of nine depots are still to be reconciled.",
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
    text: "Give it more, or let it finish?",
    detail: "The permitted working time is used up. Allow more, or finish with what there is now.",
    since: at("09:58"),
  },
  {
    ...nothing,
    id: "job_poster:model",
    kind: "model",
    job_id: decisionJobs.poster.detail.id,
    job_title: decisionJobs.poster.detail.title,
    text: "Which model should go on with it?",
    detail: "Heron Large has not answered for ten minutes. Quarry 2 could go on, for about the same price.",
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
    since: at("08:12"),
  },
  {
    ...nothing,
    id: "sw_handover",
    kind: "standing",
    job_id: null,
    job_title: "Handover note after each defect report",
    text: "Handover note after each defect report is paused.",
    detail: "Paused: The last 3 runs ended without a usable result. The defect reports name no bus.",
    since: at("06:05"),
  },
];

const hasEnded = ({ status }: JobCard) => ["complete", "partial", "blocked", "cancelled"].includes(status);

export interface DeskFacts {
  jobs: readonly JobFixture[];
  seen: boolean;
}

/** A job that ended is one line, however many questions its result leaves. */
const leftOpen = ({ detail }: JobFixture): Attention[] => {
  const open = detail.outcome?.digest.asks.filter(({ given, answers }) => given === null && !answers.some(({ act }) => act === "happened")) ?? [];
  if (open.length === 0) return [];
  const { text, look_for: reason } = open.length === 1 ? open[0]! : { text: `${open.length} things need you.`, look_for: "" };
  return [{ ...nothing, id: `${detail.id}:result`, kind: "result", job_id: detail.id, job_title: detail.title, text, detail: reason, since: detail.finished_at ?? detail.updated_at }];
};

/** What is still undecided. Tools and standing work belong to no job that could have been answered. */
function undecided({ jobs }: DeskFacts): Attention[] {
  const waiting = new Set(jobs.filter(({ detail }) => detail.needs > 0 || detail.status === "waiting").map(({ detail }) => detail.id));
  const rare = jobs.some(({ detail }) => detail.id === decisionJobs.poster.detail.id);
  return [...attention, ...(rare ? rarer : []), ...jobs.flatMap(leftOpen)]
    .filter((item) => {
      if (item.kind === "result") return true;
      if (item.kind === "tool_change" || item.kind === "standing") return true;
      if (item.question && jobs.some(({ detail }) => detail.questions.some((each) => each.id === item.id && each.answer !== null))) return false;
      return item.job_id !== null && waiting.has(item.job_id);
    })
    .toSorted((a, b) => a.since.localeCompare(b.since));
}

/** The desk of a day in the middle of things. Lists of jobs come from the jobs themselves. */
export function deskOf({ jobs, seen }: DeskFacts): Desk {
  const cards = jobs.map(({ detail }) => card(detail));
  const running = cards.filter((each) => !hasEnded(each));
  return {
    at: at("10:40"),
    attention: undecided({ jobs, seen }),
    running,
    finished: cards.filter(hasEnded).toSorted((a, b) => (b.finished_at ?? "").localeCompare(a.finished_at ?? "")).slice(0, 5).map((each) => ({ ...each, unread: !seen && (each.finished_at ?? "") > at("09:05") })),
    stopped_since: null,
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
  running: [],
  finished: [],
  stopped_since: null,
  day_spent_usd: "0",
  day_limit_usd: null,
  typical: null,
  ready: false,
  demo: false,
};
