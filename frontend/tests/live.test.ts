import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { JobDetail, LiveEvent, TraceEvent } from "@/api/contract";
import { fileOfDraft, forgetAllLive, receiveLive, settleLive, useLive, useLiveText } from "@/events/live";
import { depot } from "../fixtures/jobs/depot.ts";
import { lease } from "../fixtures/jobs/finished.ts";

// What is being written and done now, and when the stored record takes over from it.

const JOB = "job_live";
const draft = (strand: string, text: string, more: Record<string, string> = {}): LiveEvent => ({
  job_id: JOB,
  kind: "draft",
  data: { strand_id: strand, text, ...more },
});
const event = (type: string, data: Record<string, unknown>): TraceEvent => ({ seq: 1, job_id: JOB, type, actor: "engine", at: "2026-12-30T10:00:00Z", data });
const texts = () => renderHook(() => useLive(JOB)).result.current.map((each) => each.data["text"] ?? each.data["activity"]);

afterEach(forgetAllLive);

describe("text that is being written", () => {
  it("goes with the step of its own agent, and that of the others stays", () => {
    receiveLive(draft("str_lead", "The lead writes"));
    receiveLive(draft("str_assistant", "An assistant writes"));
    settleLive(event("step.finished", { step: 3, strand_id: "str_assistant" }));
    expect(texts()).toEqual(["The lead writes"]);
  });

  it("goes when its file has a new version", () => {
    receiveLive(draft("str_lead", "A memo", { deliverable_id: "dlv_memo" }));
    receiveLive(draft("str_other", "A table", { deliverable_id: "dlv_table" }));
    settleLive(event("deliverable.version", { deliverable_id: "dlv_memo", version: 2 }));
    expect(texts()).toEqual(["A table"]);
  });

  it("leaves what the job is doing in place until the job says something new or stops", () => {
    receiveLive({ job_id: JOB, kind: "activity", data: { activity: "Searching for buses" } });
    receiveLive(draft("str_lead", "Words"));
    settleLive(event("step.finished", { step: 1, strand_id: "str_lead" }));
    settleLive(event("job.status", { status: "running" }));
    expect(texts()).toEqual(["Searching for buses"]);
    settleLive(event("job.status", { status: "waiting" }));
    expect(texts()).toEqual([]);
  });
});

function live(strand: string | null, deliverable: string | null = null) {
  receiveLive(draft(strand ?? "", "Words", deliverable ? { deliverable_id: deliverable } : {}));
  return renderHook(() => useLiveText(JOB)).result.current!;
}

describe("the file a text in the making belongs to", () => {

  it("is the one it names", () => {
    expect(fileOfDraft(depot.detail, live("str_x", "dlv_named"))).toBe("dlv_named");
  });

  it("is the answer, when the agent in charge of a direct question speaks", () => {
    const lead = depot.detail.strands.find((strand) => strand.role === "lead")!;
    const answer: JobDetail = { ...lease.detail, strands: [lead] };
    expect(answer.mode).toBe("direct");
    expect(fileOfDraft(answer, live(lead.id))).toBe(answer.deliverables[0]!.id);
    expect(fileOfDraft(answer, live("str_somebody_else"))).toBeNull();
  });

  it("is none for what an agent says to itself during larger work", () => {
    const lead = depot.detail.strands.find((strand) => strand.role === "lead")!;
    expect(fileOfDraft(depot.detail, live(lead.id))).toBeNull();
  });
});
