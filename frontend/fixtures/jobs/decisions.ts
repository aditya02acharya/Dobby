import { check, clause, job, limits, spend } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// Jobs that wait for the rarer decisions: more working time, another model, and a question that
// can only be answered in the person's own words. They are on the desk of the "decisions" scenario.

const minutes: JobFixture = {
  detail: job({
    id: "job_minutes",
    title: "Minutes of the safety committee",
    request: "Write the minutes of the December safety committee from the recording.",
    status: "waiting",
    activity: "The permitted working time is used up. Allow more, or finish with what there is now.",
    created_at: at("08:55"),
    spend: spend("1.12", "0", "6.00"),
    limits: limits({ budget_usd: "6.00", working_minutes: 60 }),
    brief: { version: 1, purpose: "", audience: "The committee", success: "", clauses: [clause(1, "Write the minutes of the December safety committee from the recording.")] },
    checks: [check("minutes", 1, "Every decision in the recording is in the minutes", "not_run")],
    time: { working_seconds: 3_600, waiting_seconds: 2_520, working_limit_seconds: 3_600, deadline_at: null, unlikely_to_fit: null },
    lane: [
      { state: "working", start: at("08:55"), end: at("09:58") },
      { state: "waiting", start: at("09:58"), end: null },
    ],
  }),
  contents: [],
};

const poster: JobFixture = {
  detail: job({
    id: "job_poster",
    title: "Poster for the driver awards",
    request: "Make an A3 poster for the driver awards on 22 January.",
    status: "waiting",
    activity: "Heron Large has not answered for ten minutes. Quarry 2 could go on, for about the same price.",
    created_at: at("09:50"),
    spend: spend("0.38", "0", "4.00"),
    brief: { version: 1, purpose: "", audience: "Drivers at all nine depots", success: "", clauses: [clause(1, "Make an A3 poster for the driver awards on 22 January.")] },
    checks: [check("size", 1, "The poster is A3", "not_run")],
    questions: [
      {
        id: "qu_audience",
        text: "Should the poster name the drivers who won?",
        why: "",
        options: [],
        blocking: false,
        assumption: "No names, because the awards are a surprise",
        answer: null,
        asked_at: at("10:02"),
        answered_at: null,
      },
    ],
    lane: [
      { state: "working", start: at("09:50"), end: at("10:19") },
      { state: "waiting", start: at("10:19"), end: null },
    ],
  }),
  contents: [],
};

export const decisionJobs = { minutes, poster };
