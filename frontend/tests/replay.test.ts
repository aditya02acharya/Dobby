import { describe, expect, it } from "vitest";
import type { JobDetail, TraceEvent } from "@/api/contract";
import { inputOf } from "@/views/replay/inputs";
import { storyOf } from "@/views/replay/story";
import { command, jobRound } from "../fixtures/build.ts";
import { traceOf } from "../fixtures/history.ts";
import { jobs } from "../fixtures/jobs/index.ts";
import { courses } from "../fixtures/jobs/courses.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { tunnel } from "../fixtures/jobs/digest.ts";

const job = depot.detail;
const event = (seq: number, type: string, data: TraceEvent["data"] = {}, actor = "agent"): TraceEvent => ({ seq, job_id: job.id, type, actor, at: `2026-12-30T09:${String(seq).padStart(2, "0")}:00Z`, data });
const told = (...events: TraceEvent[]) => storyOf(events, job, []);
const only = (type: string, data?: TraceEvent["data"], actor?: string) => told(event(1, type, data, actor))[0]!;

const finished = (seq: number, status: string) => event(seq, "check.finished", { check_id: "a", name: "It adds up", status });

/** Everything `events.append` is called with. A new type belongs here and in story.ts. */
const TYPES = [
  "action.decided action.finished action.proposed action.started action.voided ask.answered ask.taken_back brief.changed brief.read changes.ready choice.changed choice.weighed check.finished check.planned check.started",
  "claim.added claim.reviewed closing.started command.applied command.covered command.received command.routed command.withdrawn conflict.found decision",
  "deliverable.added deliverable.passages deliverable.promised deliverable.rendered deliverable.stale deliverable.version fact.changed gateway.changed job.created",
  "job.deleted job.phase job.status job.title limits.changed material.added material.changed material.told kept.answered kept.changed kept.dropped kept.suggested milestone model.called model.changed",
  "model.degraded notice outcome prompt.changed question.answered question.asked reproduced round.closed round.opened round.restored settings.changed source.added spend",
  "stall.entered stall.left standing.changed step.finished step.started strand.finished strand.read strand.returned strand.started strand.told tool.finished tool.started verdict",
]
  .join(" ")
  .split(" ");

const givenAt = (minute: number, answer: number) => ({ answer, words: "", files: [], by: "Mara", at: `2026-12-30T09:0${minute}:00.5Z`, command_id: null });

describe("how it went", () => {
  it("begins with who asked, and has words for everything after it", () => {
    for (const { detail } of [...jobs, ...courses]) {
      const story = storyOf(traceOf(detail), detail, []);
      for (const { title } of story) expect(title).not.toMatch(/undefined|null|\[object|NaN/);
      expect(story[0]!.title).toBe(`${detail.requested_by} asked for this.`);
    }
  });

  it.each(TYPES)("has a sentence of its own for %s, whatever the record lacks", (type) => {
    const { title } = only(type);
    expect(title).not.toMatch(/undefined|null|\[object|NaN/);
    expect(title.toLowerCase()).not.toBe(`${type.replaceAll(".", " ")}.`);
  });

  it("shows a type it has never met", () => expect(only("tide.turned").title).toBe("Tide turned."));

  it("does not give a person words that Dobby put together, and says what they answered", () => {
    const ask = tunnel.detail.outcome!.digest.asks[0]!;
    const given = { answer: 1, words: "", files: [], by: "Mara", at: job.created_at, command_id: null };
    const words = "Still to do, as the checks have it:\n- Correct the cost.";
    const pressed = command("c_2", `Go on from the result.\n\n${words}`, { kind: "revise", put_together: true });
    const then: JobDetail = { ...job, commands: [pressed], outcome: { ...tunnel.detail.outcome!, digest: { ...tunnel.detail.outcome!.digest, asks: [{ ...ask, covers: ["check:1"], given }] } } };
    const events = [event(1, "ask.answered", { ask_id: ask.id, act: "change" }, "Mara"), event(2, "command.received", { command_id: "c_2", kind: "revise" }, "Mara"), event(3, "command.applied", { command_id: "c_2" })];
    const answer = ask.answers[1]!.label;
    expect(storyOf(events, then, [])).toMatchObject([
      { title: expect.stringContaining(`Mara answered: ${answer}`), detail: ask.text },
      { title: "Mara pressed Go on.", detail: words },
      { title: "Dobby took in “Go on”." },
    ]);
    expect(events.map((each) => inputOf(each, then))).toMatchObject([{ kind: "answered", question: ask.text, text: answer }, { kind: "wentOn", who: "Mara", text: words }, null]);
  });

  it("keeps an answer to the entry that gave it, when it was taken back or the question came again", () => {
    const ask = { ...tunnel.detail.outcome!.digest.asks[0]!, covers: ["check:1"] };
    const ended = (given: ReturnType<typeof givenAt>) => ({ ...tunnel.detail.outcome!, digest: { ...tunnel.detail.outcome!.digest, asks: [{ ...ask, given }] } });
    const rounds = [
      jobRound(1, "09:00", { outcome: ended(givenAt(3, 1)) }),
      jobRound(2, "09:05", { outcome: null }),
    ];
    const then: JobDetail = { ...job, rounds, outcome: ended(givenAt(6, 2)) };
    const events = [1, 3, 6].map((minute) => ({ ...event(minute, "ask.answered", { ask_id: ask.id }, "Mara"), at: `2026-12-30T09:0${minute}:00.6Z` }));
    expect(events.map((each) => inputOf(each, then))).toMatchObject([null, { text: ask.answers[1]!.label }, { text: ask.answers[2]!.label }]);
    const [first, second, third] = storyOf(events, then, []);
    expect(first).toMatchObject({ title: "Mara answered a question about the result.", detail: ask.text });
    expect([second!.title, third!.title]).toEqual([1, 2].map((answer) => expect.stringContaining(ask.answers[answer]!.label)));
  });

  it("says from what to what a limit and a model were changed, and who did it", () => {
    const changes = [{ field: "budget_usd", before: "8.00", after: "12.00" }];
    expect(only("limits.changed", { changes }, "Mara")).toMatchObject({ title: "Mara changed the money from $8.00 to $12.00." });
    expect(only("limits.changed", { changes: [{ field: "working_minutes", before: null, after: 90 }] }, "Mara").title).toBe("Mara changed the working time to 1 h 30 min.");
    expect(only("limits.changed", { changes: [{ field: "budget_usd", before: "8", after: null }] }, "Mara").title).toContain("no limit of its own now");
    expect(only("limits.changed", { part: "people" }, "Mara").title).toBe("Mara changed who may see or approve this.");
    expect(only("model.changed", { from: "gw/heron-large", to: "gw/quarry-2" }, "Mara").title).toMatch(/^Mara changed the model from .*eron.* to .*uarry/);
    expect(only("fact.changed", { key: "price.kwh", from: "0.20", to: "0.24" }).title).toBe("Dobby changed “price kwh” from 0.20 to 0.24.");
  });

  it("says of a failed check when it passed later", () => {
    const story = told(finished(1, "failed"), finished(2, "failed"), finished(3, "passed"), finished(4, "failed"));
    expect(story[0]!.title).toBe("A check failed: It adds up. Passed at 09:03.");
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
    expect(only("brief.changed", data, "Mara")).toMatchObject({ title: "Line 1 goes by what Mara answered." });
    expect(only("brief.changed", { ...data, changes: ["reworded"] }, "Mara")).toMatchObject({ title: "Mara changed line 1." });
  });

  it("marks what Dobby supplied", () => {
    expect(only("question.asked", { asked: false, text: "How long?" })).toMatchObject({ guess: true });
    expect(only("question.asked", { asked: true, text: "How long?" })).toMatchObject({ guess: false });
  });

  it("leads from a saved version to the work as it was", () => {
    const data = { deliverable_id: "del_paper", title: "Paper", version: 3 };
    expect(only("deliverable.version", data, "Mara")).toMatchObject({ title: "Mara saved version 3 of “Paper”.", version: { deliverable: "del_paper", number: 3 } });
  });
});
