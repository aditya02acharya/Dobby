import { check, clause, content, deliverable, job, nothingToDigest, source, spend, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// Earlier runs of standing work, for its history. Each is an ordinary job that names the work.

function run(id: string, title: string, work: string, date: string, cost: string, headline: string): JobFixture {
  const from = at(`2026-12-${date}`);
  const until = new Date(Date.parse(from) + 6 * 60_000).toISOString();
  return {
    detail: job({
      id,
      title,
      request: title,
      status: "complete",
      standing_id: work,
      created_at: from,
      updated_at: until,
      spend: spend(cost, "0", "1.00"),
      outcome: { status: "complete", headline, summary: "", gaps: [], disclosures: [], said: "", shown: [], not_tried: [], usual: [], ended_by: "handed_in", digest: nothingToDigest, guesses: [], sent: [], decided_at: until },
      brief: { version: 1, purpose: "", audience: "Operations", success: "", clauses: [clause(1, title)] },
      checks: [check("source", 1, "Every figure is in its source", "passed")],
      deliverables: [deliverable(`del_${id}`, "answer", "Note", "note.md", [version(1, `2026-12-${date}`)])],
      sources: [source(1, "Ticket sales, weekly export")],
    }),
    contents: [content(`del_${id}`, 1, `${headline}\n`)],
  };
}

const ridership = "Monday ridership note";

export const runs: JobFixture[] = [
  run("job_ridership_28", ridership, "sw_ridership", "28 06:30", "0.31", "Ridership fell 34% on the week before, as it does every Christmas."),
  run("job_ridership_21", ridership, "sw_ridership", "21 06:30", "0.29", "Ridership rose 2% on the week before. Route 12 carried most of it."),
  run("job_ridership_14", ridership, "sw_ridership", "14 06:30", "0.33", "Ridership was level with the week before."),
  run("job_planning_11", "Planning notices near Ferrow Lane", "sw_planning", "11 14:20", "0.12", "One new notice: a warehouse extension at 14 Ferrow Lane. Comments close on 8 January."),
];
