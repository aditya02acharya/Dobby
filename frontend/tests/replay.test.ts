import { describe, expect, it } from "vitest";
import { momentOf, standingAt } from "@/views/replay/story";
import { traceOf } from "../fixtures/history.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { partial } from "../fixtures/jobs/finished.ts";
import type { TraceEvent } from "@/api/contract";

const job = depot.detail;
const trace = traceOf(job);
const end = trace.at(-1)!.seq;
const event = (seq: number, type: string, data: TraceEvent["data"]): TraceEvent => ({ seq, job_id: "j", type, actor: "agent", at: "2026-12-30T09:00:00Z", data });

const told = (type: string) => trace.filter((each) => each.type === type).map((each) => momentOf(each, job, []));

describe("standingAt", () => {
  it("knows nothing that came later", () => {
    const start = standingAt(trace, 1);
    expect(start).toMatchObject({ spentUsd: 0, sources: [], claims: [], step: 0 });
    const read = trace.find((each) => each.type === "source.added")!;
    expect(standingAt(trace, read.seq - 1).sources).toHaveLength(0);
    expect(standingAt(trace, read.seq).sources).toHaveLength(1);
  });

  it("ends where the job is", () => {
    const now = standingAt(trace, end);
    expect(now.spentUsd).toBeCloseTo(Number(job.spend.spent_usd), 2);
    expect(now.sources).toHaveLength(job.sources.length);
    expect(now.claims).toHaveLength(job.claims.length);
    expect(now.checks.get("ck_inputs")).toBe("failed");
    expect(now.openQuestions).toEqual(["qu_window"]);
    expect([...now.versions]).toContainEqual(["del_paper", 6]);
  });

  it("replaces a payment when a better figure arrives", () => {
    const events = [event(1, "spend", { entry_id: "a", usd: "0.10" }), event(2, "spend", { entry_id: "b", usd: null }), event(3, "spend", { entry_id: "a", usd: "0.25" })];
    expect(standingAt(events, 2).spentUsd).toBeCloseTo(0.1);
    expect(standingAt(events, 3).spentUsd).toBeCloseTo(0.25);
  });

  it("follows checks as they are planned, go out of date and are dropped", () => {
    const events = [
      event(1, "check.planned", { added: ["a", "b"], stale: [], removed: [] }),
      event(2, "check.finished", { check_id: "a", status: "passed" }),
      event(3, "check.planned", { added: [], stale: ["a"], removed: ["b"] }),
    ];
    expect([...standingAt(events, 2).checks]).toEqual([["a", "passed"], ["b", "not_run"]]);
    expect([...standingAt(events, 3).checks]).toEqual([["a", "stale"]]);
  });
});

describe("momentOf", () => {
  it("tells what happened in words, and who did it when that was a person", () => {
    expect(told("command.received")[0]).toMatchObject({ by: "Mara Lindqvist", turning: true });
    expect(told("source.added")[0]).toMatchObject({ title: "Read “Vehicle delivery schedule”", by: null });
    expect(told("check.finished").find((each) => each.failed)?.title).toBe("Failed: Changing the price does not change option C");
  });

  it("keeps payments and steps out of the way", () => {
    expect([...told("spend"), ...told("step.started")].every((each) => each.small)).toBe(true);
  });

  it("has words for everything the engine records, and shows a type it has never met", () => {
    for (const each of [...trace, ...traceOf(partial.detail)]) expect(momentOf(each, job, []).title).not.toMatch(/undefined|null|\[object/);
    expect(momentOf(event(1, "tide.turned", {}), job, []).title).toBe("Tide turned");
  });
});
