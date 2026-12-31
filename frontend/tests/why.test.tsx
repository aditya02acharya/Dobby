import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Claim, Conflict, Digest, JobDetail, Why } from "@/api/contract";
import type { JobSearch } from "@/app/search";
import { DecidingProvider } from "@/views/job/digest/deciding";
import type { ProofValue } from "@/views/job/proof";
import { Proof } from "@/views/job/proof";
import { asItWas } from "@/views/job/rounds/asItWas";
import { Grounds } from "@/views/job/why/Grounds";
import { groupsOf } from "@/views/job/why/sourceGroups";
import { Sources } from "@/views/job/why/Sources";
import { besides, standsOn } from "@/views/job/why/standsOn";
import { claim, passage, source } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";

const guess = { ref: "p1", text: "The window is nine hours.", why: "", changes: "result" as const, question_id: null, clause_id: null };
const from = (number: number, of: number, more: Partial<Claim> = {}) => claim(number, `Statement ${number}`, [passage(of, `Words ${number}`)], more);
const follows = (number: number, inputs: number[], more: Partial<Claim> = {}) => claim(number, `Statement ${number}`, [], { kind: "interpretation", inputs, ...more });
const inWork = { deliverable_ids: ["del_paper"] };

function draw(children: ReactNode, more: Partial<JobDetail>, value: Partial<ProofValue> = {}) {
  const go = vi.fn<(patch: JobSearch) => void>();
  const job: JobDetail = { ...depot.detail, if_stopped_now: null, claims: [], conflicts: [], ...more };
  const proof: ProofValue = { job, search: {}, go, open: () => undefined, mayAct: true, ended: false, about: null, earlier: null, now: { mayAct: true, ended: false }, instruct: () => undefined, ...value };
  const { container } = render(
    <Proof value={proof}>
      <DecidingProvider>{children}</DecidingProvider>
    </Proof>,
  );
  return { go, container };
}

describe("what a statement falls with", () => {
  it("is nothing for one that only repeats a source", () => {
    expect(standsOn({ claims: [from(1, 1)], guesses: [guess] }, from(1, 1))).toBeNull();
  });

  it("begins with what is in doubt, also when the doubt lies deeper", () => {
    const doubtful = claim(3, "Doubtful", [passage(1, "x", { support: "contradicted" })]);
    const claims = [from(1, 1), follows(2, [3]), doubtful, follows(4, [1, 2, 3])];
    expect(standsOn({ claims, guesses: [] }, claims[3]!)!.statements.map((each) => [each.claim.number, each.trouble])).toEqual([
      [2, "Something that this follows from is not certain."],
      [3, "The source contradicts this."],
      [1, ""],
    ]);
  });

  it("names a guess behind any of them once, and none that somebody has confirmed", () => {
    const claims = [from(1, 1, { guesses: ["p1", "p2", "line 2"] }), follows(2, [1], { guesses: ["p1"] }), follows(3, [2])];
    expect(standsOn({ claims, guesses: [guess, { ...guess, ref: "p2" }] }, claims[2]!)!.guesses.map(({ ref }) => ref)).toEqual(["p1", "p2"]);
    expect(standsOn({ claims, guesses: [] }, claims[2]!)!.guesses).toEqual([]);
  });

  it("ends with statements that name one another", () => {
    const claims = [follows(1, [2]), follows(2, [1])];
    expect(standsOn({ claims, guesses: [] }, claims[0]!)!.statements).toHaveLength(1);
  });

  it("leaves passages, working and what was confirmed in the record", () => {
    const rest = { text: "", source_id: null, evidence_id: null, ref: "", guess: false };
    const record: Why = { title: "", by: "", at: null, event_seq: null, checked: "", if_wrong: "", open_ref: "", rests_on: [{ ...rest, evidence_id: "ev" }, { ...rest, text: "2 + 2" }, { ...rest, ref: "c1" }, { ...rest, ref: "p1" }, { ...rest, ref: "p2" }] };
    const claims = [from(1, 1), follows(2, [1], { guesses: ["p1", "p2"] })];
    expect(besides(record, standsOn({ claims, guesses: [guess] }, claims[1]!)!).rests_on.map(({ evidence_id: id, text, ref }) => id ?? (text || ref))).toEqual(["ev", "2 + 2", "p2"]);
  });

  it("takes what an earlier round assumed, and not what is assumed now", () => {
    const round = { ...depot.detail, number: 1, opened_at: "", closed_at: null, versions: {}, sources: [], outcome: { ...depot.detail.if_stopped_now!, guesses: [guess] } };
    expect(asItWas({ ...depot.detail, guesses: [] }, round as unknown as Parameters<typeof asItWas>[1]).guesses).toEqual([guess]);
  });

  it("shows six, of seven five, and leads on to each", () => {
    const many = Array.from({ length: 9 }, (_, at) => ({ ...guess, ref: `p${at}` }));
    const inputs = [1, 2, 3, 4, 5, 6, 7];
    const claims = [...inputs.map((number) => from(number, 1)), follows(8, inputs), follows(9, inputs.slice(1))];
    const of = (number: number) => <Grounds grounds={standsOn({ claims, guesses: [guess] }, claims[number - 1]!)!} />;
    const { go } = draw(of(8), { claims });
    expect(screen.getByText("2 more").closest("details")!.open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Statement 1" }));
    expect(go).toHaveBeenCalledWith({ claim: 1, why: undefined, check: undefined, clause: undefined });
    expect(draw(of(9), { claims }).container.querySelector("details")).toBeNull();
    expect(draw(<Grounds grounds={{ statements: [], guesses: many }} />, {}).container.querySelector("summary")!.textContent).toBe("4 more");
  });
});

describe("groupsOf", () => {
  const sources = [source(1, "One"), source(2, "Two"), source(3, "Three")];

  it("counts a statement once for a source, and also those behind what stands in the work", () => {
    const claims = [
      claim(1, "a", [passage(1, "x"), passage(1, "y")], inWork),
      from(2, 2),
      follows(3, [2], inWork),
      from(4, 3),
    ];
    const { used, others } = groupsOf({ sources, claims });
    expect(used.map((each) => [each.source.title, each.statements])).toEqual([["One", 1], ["Two", 1]]);
    expect(others.map(({ title }) => title)).toEqual(["Three"]);
  });

  it("puts first what does not show all that is said, and does not count what is only worded differently or not judged", () => {
    const near = claim(1, "a", [passage(1, "x", { located: "near" })], inWork);
    const open = claim(2, "b", [passage(1, "y", { support: "not_judged" })], inWork);
    const partly = claim(3, "c", [passage(2, "z", { support: "partial" })], inWork);
    const shownElsewhere = claim(4, "d", [passage(1, "v"), passage(3, "w", { support: "partial" })], inWork);
    expect(groupsOf({ sources, claims: [shownElsewhere] }).used.map(({ short }) => short)).toEqual([0, 0]);
    expect(groupsOf({ sources, claims: [near, open, partly] }).used.map((each) => [each.source.title, each.short])).toEqual([["Two", 1], ["One", 0]]);
  });
});

describe("Sources", () => {
  const conflict: Conflict = { id: "cf", summary: "Two dates", effect: "", claim_ids: [], source_ids: [], positions: [{ value: "May", source_id: "src_1", deliverable_id: null, note: "" }, { value: "June", source_id: null, deliverable_id: "del_paper", note: "" }], resolved: false, resolution: "", settled_by: "" };

  it("says who disagrees, unless the page tells it already", () => {
    draw(<Sources />, { conflicts: [conflict] });
    expect(screen.getByText("They disagree").parentElement!.textContent).toContain("Not settled.");
    expect(screen.getByText("June").parentElement!.textContent).toContain(depot.detail.deliverables.find(({ id }) => id === "del_paper")!.title);
    const digest = { asks: [], still_to_do: [], look_at: [], minor: [{ text: "Two dates", findings: [], covers: ["conflict:cf"] }], came_of_it: "" };
    const { container } = draw(<Sources />, { status: "partial", conflicts: [conflict], outcome: { ...depot.detail.if_stopped_now!, digest } });
    expect(container.textContent).not.toContain("They disagree");
  });

  it("says who disagrees while the job waits, because what it would ask at its end stands nowhere yet", () => {
    const ask = { id: "a", text: "Which date?", covers: ["conflict:cf"], given: null, spots: [], answers: [], passages: [] };
    const digest = { asks: [ask], still_to_do: [], look_at: [], minor: [], came_of_it: "" } as unknown as Digest;
    const waiting: Partial<JobDetail> = { status: "waiting", conflicts: [conflict], if_stopped_now: { ...depot.detail.if_stopped_now!, digest } };
    expect(draw(<Sources />, waiting).container.textContent).toContain("They disagree");
    expect(draw(<Sources />, waiting, { ended: true }).container.textContent).not.toContain("They disagree");
  });

  it("is the plain list where no statement stands in the work, and of an earlier round", () => {
    const { container } = draw(<Sources />, { claims: [from(1, 1)] });
    expect(container.querySelectorAll("li")).toHaveLength(depot.detail.sources.length);
    const earlier = { number: 1 } as unknown as NonNullable<ProofValue["earlier"]>;
    expect(draw(<Sources />, { claims: [from(1, 1, inWork)] }, { earlier }).container.textContent).not.toContain("The work rests on");
  });
});
