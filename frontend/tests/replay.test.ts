import { describe, expect, it } from "vitest";
import type { TraceEvent } from "@/api/contract";
import { storyOf } from "@/views/replay/story";
import { traceOf } from "../fixtures/history.ts";
import { jobs } from "../fixtures/jobs/index.ts";
import { depot } from "../fixtures/jobs/depot.ts";

const job = depot.detail;
const event = (seq: number, type: string, data: TraceEvent["data"] = {}, actor = "agent"): TraceEvent => ({ seq, job_id: job.id, type, actor, at: `2026-12-30T09:${String(seq).padStart(2, "0")}:00Z`, data });
const told = (...events: TraceEvent[]) => storyOf(events, job, []);
const only = (type: string, data?: TraceEvent["data"], actor?: string) => told(event(1, type, data, actor))[0]!;

const finished = (seq: number, status: string) => event(seq, "check.finished", { check_id: "a", name: "It adds up", status });

const saved = (seq: number, actor: string) => event(seq, "deliverable.version", { deliverable_id: "del_paper", title: "Paper", version: seq }, actor);

/** Everything `events.append` is called with. A new type belongs here and in story.ts. */
const TYPES = [
  "action.decided action.finished action.proposed action.started action.voided brief.changed brief.read changes.ready choice.changed choice.weighed check.finished check.planned check.started",
  "claim.added claim.reviewed closing.started command.applied command.covered command.received command.routed command.withdrawn conflict.found decision",
  "deliverable.added deliverable.passages deliverable.promised deliverable.rendered deliverable.stale deliverable.version fact.changed gateway.changed job.created",
  "job.deleted job.phase job.status job.title limits.changed material.added material.changed material.told kept.answered kept.changed kept.dropped kept.suggested milestone model.called model.changed",
  "model.degraded notice outcome prompt.changed question.answered question.asked reproduced round.closed round.opened round.restored settings.changed source.added spend",
  "stall.entered stall.left standing.changed step.finished step.started strand.finished strand.read strand.returned strand.started strand.told tool.finished tool.started verdict",
]
  .join(" ")
  .split(" ");

describe("how it went", () => {
  it("comes down to what each job turned on", () => {
    for (const { detail } of jobs) {
      const story = storyOf(traceOf(detail), detail, []);
      const turns = story.filter(({ turning }) => turning);
      expect(turns.length).toBeLessThanOrEqual(15 + detail.round);
      for (const { title } of story) expect(title).not.toMatch(/undefined|null|\[object|NaN/);
      expect(turns[0]!.title).toBe("Mara Lindqvist asked for this.");
    }
  });

  it.each(TYPES)("has a sentence of its own for %s, whatever the record lacks", (type) => {
    const { title } = only(type);
    expect(title).not.toMatch(/undefined|null|\[object|NaN/);
    expect(title.toLowerCase()).not.toBe(`${type.replaceAll(".", " ")}.`);
  });

  it("shows a type it has never met", () => expect(only("tide.turned").title).toBe("Tide turned."));

  it("says from what to what a limit and a model were changed, and who did it", () => {
    const changes = [{ field: "budget_usd", before: "8.00", after: "12.00" }];
    expect(only("limits.changed", { changes }, "Mara")).toMatchObject({ title: "Mara changed the money from $8.00 to $12.00.", turning: true });
    expect(only("limits.changed", { changes: [{ field: "working_minutes", before: null, after: 90 }] }, "Mara").title).toBe("Mara changed the working time to 1 h 30 min.");
    expect(only("limits.changed", { changes: [{ field: "budget_usd", before: "8", after: null }] }, "Mara").title).toContain("no limit of its own now");
    expect(only("limits.changed", { part: "people" }, "Mara").title).toBe("Mara changed who may see or approve this.");
    expect(only("model.changed", { from: "gw/heron-large", to: "gw/quarry-2" }, "Mara").title).toMatch(/^Mara changed the model from .*eron.* to .*uarry/);
    expect(only("fact.changed", { key: "price.kwh", from: "0.20", to: "0.24" }).title).toBe("Dobby changed “price kwh” from 0.20 to 0.24.");
  });

  it("says of a failed check when it was repaired, and counts one trouble once", () => {
    const story = told(finished(1, "failed"), finished(2, "failed"), finished(3, "passed"), finished(4, "failed"));
    expect(story.map(({ turning }) => turning)).toEqual([true, false, false, true]);
    expect(story[0]!.title).toBe("A check failed: It adds up. Repaired at 09:03.");
    expect(story[3]!.title).toBe("A check failed: It adds up.");
  });

  it("says how it ended once", () => {
    expect(only("outcome", { status: "complete", headline: "Complete" }).title).toBe("Complete.");
    expect(only("outcome", { status: "partial", headline: "Partial: 23 checks not made" }).title).toBe("Partial: 23 checks not made.");
    expect(only("outcome", { status: "complete", headline: "104 buses run" }).title).toBe("Complete. 104 buses run.");
  });

  it("does not say of an answer that the person changed the brief as well", () => {
    const [clause] = job.brief.clauses;
    const data = { version: 2, clause_id: clause!.id, changes: ["changed by an answer"] };
    expect(only("brief.changed", data, "Mara")).toMatchObject({ title: "Line 1 goes by what Mara answered.", turning: false });
    expect(only("brief.changed", { ...data, changes: ["reworded"] }, "Mara")).toMatchObject({ title: "Mara changed line 1.", turning: true });
  });

  it("marks what Dobby supplied", () => {
    expect(only("question.asked", { asked: false, text: "How long?" })).toMatchObject({ guess: true, turning: true });
    expect(only("question.asked", { asked: true, text: "How long?" })).toMatchObject({ guess: false });
  });

  it("turns on the first version of a file and on those of a person", () => {
    const story = told(saved(1, "agent"), saved(2, "agent"), saved(3, "Mara"));
    expect(story.map(({ turning }) => turning)).toEqual([true, false, true]);
    expect(story[2]).toMatchObject({ version: { deliverable: "del_paper", number: 3 } });
  });
});
