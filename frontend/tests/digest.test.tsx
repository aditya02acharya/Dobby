import { describe, expect, it } from "vitest";
import type { Deliverable, Digest, Gap, JobDetail, Outcome, Spot, StillToDo } from "@/api/contract";
import { digestMark } from "@/views/job/brief/standing";
import { digestOf } from "@/views/job/digest/plain";
import { addressOf, isFindable, looksOf, placesIn, placeWords } from "@/views/job/digest/spots";
import type { LineFacts } from "@/views/job/digest/standing";
import { lineOf } from "@/views/job/digest/standing";
import { check, claim, nothingToDigest, passage } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { cups, kitchen, tunnel } from "../fixtures/jobs/digest.ts";
import { offer } from "../fixtures/jobs/results.ts";

const spot: Spot = tunnel.detail.outcome!.digest.asks[0]!.spots[0]!;
const fault = (names: string[], unchecked = false): StillToDo => ({ id: names.join(), names, does: "Correct it.", note: "", unchecked, may_leave: true, spots: [spot], clause_ids: [], covers: [] });

function line(job: Partial<LineFacts["job"]> = {}, digest: Partial<Digest> = {}, open = 0, hasDecided = false) {
  const base = { ...depot.detail, status: "partial" as const, mode: "work" as LineFacts["job"]["mode"], actions: [], outcome: null, ...job };
  return lineOf({ job: base, digest: { ...nothingToDigest, ...digest }, open, mine: open, hasDecided });
}

describe("the line under the title", () => {
  it("names two places that are wrong and counts the rest, each name once", () => {
    const { worth } = line({}, { still_to_do: [fault(["the cost", "the grant"]), fault(["the cost", "the date"])] });
    expect(worth).toMatchObject({ words: "Dobby can fix:", places: [{ name: "the cost" }, { name: "the grant" }], more: 1 });
  });

  it("says what is only unchecked where nothing is wrong, and leaves it out where something is", () => {
    expect(line({}, { still_to_do: [fault(["Report"], true)] }).worth).toMatchObject({ words: "Not checked yet:", places: [{ name: "Report" }] });
    expect(line({}, { still_to_do: [fault(["Report"], true), fault(["the cost"])] }).worth).toMatchObject({ words: "Dobby can fix:", places: [{ name: "the cost" }], more: 0 });
  });

  it("says that there is no result only where nothing was made and nothing went out", () => {
    const deliverables = depot.detail.deliverables.map((each) => ({ ...each, current_version: 0, versions: [] }));
    const action = offer.detail.actions[0]!;
    expect(line({ deliverables }).worth?.words).toBe("There is no result.");
    expect(line({ deliverables, actions: [{ ...action, status: "proposed" }] }).worth?.words).toBe("There is no result.");
    for (const status of ["confirmed", "unknown"] as const) expect(line({ deliverables, actions: [{ ...action, status }] }).worth).toBeNull();
    expect(line({ deliverables, status: "cancelled" }).worth, "the stamp says it").toBeNull();
  });

  it("counts what needs somebody, and says when nothing does", () => {
    expect(line({}, {}, 2).needs).toBe("Two things need you.");
    expect(line({ status: "complete" }).needs).toBe("No open questions.");
    expect(line({}, {}, 0, true).needs).toBe("No open questions. The changes are not made yet.");
    expect(line({}, { still_to_do: [fault(["the cost"])] }, 0, true).needs, "Dobby has more to do").toBe("");
    expect(line({ status: "blocked" }).needs).toBe("");
  });

  it("does not say that nothing is open where the agent said something with the result", () => {
    const outcome = { ...offer.detail.outcome!, said: "Open: whether the timetable holds." };
    expect(line({ status: "complete", outcome }).needs).toBe("Nothing needs you.");
    expect(line({ status: "complete", outcome: { ...outcome, said: "" } }).needs).toBe("No open questions.");
  });

  it("does not say that it needs somebody who may not decide", () => {
    const facts = { job: { ...depot.detail, status: "partial" as const, actions: [], outcome: null }, digest: nothingToDigest, mine: 0, hasDecided: false };
    expect(lineOf({ ...facts, open: 1 }).needs).toBe("1 question is not decided.");
    expect(lineOf({ ...facts, open: 3 }).needs).toBe("3 questions are not decided.");
    expect(lineOf({ ...facts, open: 3, mine: 2 }).needs).toBe("Two things need you.");
  });

  it("says what came of it, the news of a run first, and else the first place", () => {
    const look_at = [
      { head: "A guess", short: "", note: "", act_by: null, spot: null, covers: [] },
      { head: "By 26 January", short: "", note: "", act_by: null, spot, covers: [] },
    ];
    expect(line({ standing_id: null, news: "Two more." }, { came_of_it: "It is cheaper.", look_at })).toMatchObject({ came: "It is cheaper.", look: null });
    expect(line({ standing_id: "st_1", news: "Two more." }, { came_of_it: "It is cheaper." }).came).toBe("Two more.");
    expect(line({}, { look_at })).toMatchObject({ came: "", look: { name: "By 26 January", key: "look1" } });
  });

  it("names what went out", () => {
    const { actions, outcome } = offer.detail;
    expect(line({ actions, outcome }).sent.map(({ id }) => id)).toEqual(outcome!.sent);
  });

  it("is not there for a quick answer that is complete", () => {
    expect(line({ status: "complete", mode: "direct" }, { came_of_it: "It is." }, 0)).toEqual({ worth: null, sent: [], needs: "", came: "", look: null });
  });
});

const gap = (id: string): Gap => ({ text: `${id} is wrong.`, to_do: "", finding: "", check_id: id, clause_id: null, also: [], resolution: "" });

describe("a job without a digest", () => {
  const outcome: Outcome = { ...depot.detail.if_stopped_now!, status: "partial", headline: "Partial", gaps: [], disclosures: [], guesses: [], not_tried: [], digest: nothingToDigest };
  const read = (job: Partial<JobDetail>, more: Partial<Outcome>) =>
    digestOf({ ...depot.detail, status: "partial", claims: [], conflicts: [], actions: [], ...job, outcome: { ...outcome, ...more } });

  it("has its gaps as things to do, and keeps the digest of one that has it", () => {
    const { digest, isPlain } = read({ checks: [check("total", null, "Total", "failed")] }, { gaps: [gap("ck_total")] });
    expect(isPlain).toBe(true);
    expect(digest.still_to_do).toMatchObject([{ does: "ck_total is wrong.", may_leave: true, covers: ["check:ck_total"] }]);
    expect(digestOf(kitchen.detail)).toEqual({ digest: kitchen.detail.outcome!.digest, isPlain: false });
  });

  it("makes one entry of the checks that nobody has made", () => {
    const checks = [check("a", null, "A", "stale"), check("b", null, "B", "not_run"), check("c", null, "C", "failed")];
    const { digest } = read({ checks }, { gaps: checks.map(({ id }) => gap(id)) });
    expect(digest.still_to_do.map(({ unchecked, covers }) => [unchecked, covers.length])).toEqual([[false, 1], [true, 2]]);
  });

  it("asks nothing of a job that was stopped or is at work", () => {
    for (const status of ["cancelled", "running", "queued"] as const) {
      expect(read({ status, checks: [check("total", null, "Total", "failed")] }, { gaps: [gap("ck_total")] }).digest).toEqual(nothingToDigest);
    }
  });

  it("asks whether something arrived that nobody can tell", () => {
    const { digest } = read({ actions: [{ ...offer.detail.actions[0]!, status: "unknown" }], checks: [] }, {});
    expect(digest.asks).toMatchObject([{ answers: [{ act: "happened" }, { act: "did_not_happen" }] }]);
  });

  it("lists a statement in doubt only where no text can say it under its words", () => {
    const claims = [claim(1, "It is so", [passage(1, "it is not", { support: "contradicted" })])];
    const as = (kind: "document" | "slides") => read({ claims, checks: [], deliverables: [{ ...depot.detail.deliverables[0]!, kind }] }, {}).digest.look_at.map(({ head }) => head);
    expect(as("slides")).toEqual(["It is so"]);
    expect(as("document")).toEqual([]);
  });

  it("leaves an assumption to the line of the brief that says it in the same words", () => {
    const [clause] = depot.detail.brief.clauses;
    const brief = { ...depot.detail.brief, clauses: [{ ...clause!, id: "cl_g", text: "In the brief.", origin: "assumed" as const, changed_by: [] }] };
    const guess = { why: "", changes: "result" as const, question_id: null };
    const guesses = [
      { ...guess, ref: "p1", text: "In the brief", clause_id: "cl_g" },
      { ...guess, ref: "p2", text: "With tax", clause_id: "cl_g" },
      { ...guess, ref: "p3", text: "In no line", clause_id: null },
    ];
    expect(read({ brief, checks: [] }, { guesses }).digest.look_at.map(({ head }) => head)).toEqual(["Dobby assumed: With tax", "Dobby assumed: In no line"]);
  });
});

const { digest: asked } = cups.detail.outcome!;
const decided = (command_id: string | null): Digest => ({
  ...asked,
  asks: asked.asks.map((ask) => ({ ...ask, given: { answer: 0, words: "", files: [], by: "Mara Lindqvist", at: "2026-12-30T10:00:00Z", command_id } })),
});

describe("places in the work", () => {
  const digest = asked;
  const ask = digest.asks[0]!;
  const looks = (more: Partial<Parameters<typeof looksOf>[1]>) => looksOf(digest, { at: ask, pointed: null, went: null, ...more });

  it("are those of one version of one file", () => {
    expect(placesIn(digest, { deliverable_id: ask.spots[0]!.deliverable_id, version: 1 })).toHaveLength(4);
    expect(placesIn(digest, { deliverable_id: ask.spots[0]!.deliverable_id, version: 2 })).toEqual([]);
  });

  it("can be opened only where the sheet can mark them", () => {
    const [made] = cups.detail.deliverables;
    const file = { ...made!, versions: [{ ...made!.versions[0]!, page_count: 0 }] };
    const { spots } = ask;
    const can = (more: Partial<Spot>, as: Partial<Deliverable> = {}, others: Deliverable[] = []) => isFindable({ deliverables: [{ ...file, ...as }, ...others] }, { ...spots[0]!, ...more });
    const pages = { versions: [{ ...file.versions[0]!, page_count: 3 }] };
    expect(can({})).toBe(true);
    expect(can({ steps: ["Press Start"] }), "it takes steps first").toBe(false);
    expect(can({ version: 7 }), "it is not on the page").toBe(false);
    expect(can({ deliverable_id: "del_gone" })).toBe(false);
    expect(can({ text_start: null })).toBe(false);
    expect(can({}, { kind: "slides", ...pages }), "a deck is shown as its slides").toBe(false);
    expect(can({ kind: "page", start: 2 }, { kind: "slides", ...pages })).toBe(true);
    expect(can({ kind: "page", start: 4 }, { kind: "slides", ...pages }), "there are three").toBe(false);
    expect(can({ kind: "page", start: 2 }), "it has no pages").toBe(false);
    expect(can({}, { kind: "software", media_type: "text/x-python" }), "code has lines").toBe(false);
    expect(can({ kind: "lines", start: 2 }, { kind: "software", media_type: "text/x-python" })).toBe(true);
    expect(can({ kind: "lines", start: 2 })).toBe(false);
    expect(can({ kind: "cells", cells: "A1" })).toBe(false);
    expect(can({ kind: "element" }, { media_type: "text/html" })).toBe(false);
    expect(can({ kind: "file" }), "the only file is on the page").toBe(false);
    const other = { ...file, id: "del_other" };
    expect(can({ kind: "file" }, {}, [other])).toBe(true);
    expect(can({ kind: "file", part: "under the lines" }, {}, [other]), "nobody can mark a part of a picture").toBe(false);
    expect(can({ kind: "file" }, { same_as: "del_other" }, [other]), "it shares the tab of the other").toBe(false);
    expect(can({ kind: "file", path: "a.tif" }, { media_type: "application/zip" })).toBe(true);
  });

  it("are lit for the open question, and show in blue what an answer would make of them", () => {
    expect(looks({}).get("ask0.0")).toMatchObject({ lit: true });
    expect(looks({}).get("ask0.0")!.becomes).toBeUndefined();
    const [first] = ask.answers;
    const pointed = looks({ pointed: first! });
    expect(pointed.get("ask0.0")).toMatchObject({ becomes: first!.shows[0]!.becomes });
    expect(pointed.get("ask0.0")!.ink).toBeFalsy();
    expect(pointed.get("ask0.1"), "it replaces nothing there").toMatchObject({ adds: first!.shows[1]!.adds });
    expect(pointed.get("ask0.1")!.becomes ?? null).toBeNull();
  });

  it("are said by name first, and then how to get there", () => {
    expect(placeWords({ ...ask.spots[0]!, words: "Question 7", steps: ["Answer 1 to 6"] })).toBe("Question 7. To get there: Answer 1 to 6");
    expect(addressOf({ ...ask.spots[0]!, kind: "page", start: 5 }), "a document opens as its text otherwise").toMatchObject({ view: "pages", page: 5 });
  });

  it("show in ink what somebody decided, until Dobby has begun with it", () => {
    const at = { at: null, pointed: null, went: null };
    expect(looksOf(decided(null), at).get("ask0.0")).toMatchObject({ ink: true });
    expect(looksOf(decided("cmd_2"), at).get("ask0.0")?.becomes ?? null).toBeNull();
  });
});

it("a line of the brief says whose turn it is, and what became of an answer", () => {
  const digest = asked;
  const clause = cups.detail.brief.clauses.find(({ id }) => id === "cl_3")!;
  const answered = (answer: number) => ({ ...digest, asks: digest.asks.map((ask) => ({ ...ask, answers: [ask.answers[0]!, { ...ask.answers[1]!, act: "settle" as const }], given: { answer, words: "", files: [], by: "", at: "", command_id: null } })) });
  expect(digestMark(clause, digest, true)?.words).toBe("Waits for you");
  expect(digestMark(clause, digest, false)?.words, "somebody else may").toBe("Not decided");
  expect(digestMark(clause, answered(0), true)?.words).toBe("Changes as you decided");
  expect(digestMark(clause, answered(1), true)?.words).toBe("As you decided");
  expect(digestMark(clause, { ...nothingToDigest, still_to_do: [{ ...fault(["it"]), clause_ids: ["cl_3"] }] }, true)?.words).toBe("Dobby still has to");
  expect(digestMark(clause, nothingToDigest, true)).toBeNull();
});
