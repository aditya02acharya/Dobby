import { expect, test } from "vitest";
import type { TraceEvent } from "@/api/contract";
import type { Opened } from "@/views/replay/fold";
import { spanWords } from "@/views/replay/story";
import { drawn, few, isPlain } from "@/views/replay/fold";
import { changedIn, linesOf, readable, sizeOf } from "@/views/replay/lines";
import { roundsOf } from "@/views/replay/stages";
import { traceOf } from "../fixtures/history.ts";
import { courses } from "../fixtures/jobs/courses.ts";
import { jobs } from "../fixtures/jobs/index.ts";

const all = [...courses, ...jobs].map(({ detail }) => ({ name: detail.id, detail, events: traceOf(detail) }));
const known = (name: string) => all.find((each) => each.name === name)!;
const of = (name: string) => roundsOf(known(name).events, known(name).detail);
const shut: Opened = { rounds: new Set(), middles: new Set(), older: false };
const seen = (name: string, open = shut) => drawn(of(name), open).parts.flatMap(({ stages }) => stages);

test.each(all)("$name: every version is in exactly one stage, and every entry in one at most", ({ events, detail }) => {
  const stages = roundsOf(events, detail).flatMap((each) => each.stages);
  expect(stages.flatMap((each) => each.made).filter((each) => each.kind === "version").length).toBe(events.filter((each) => each.type === "deliverable.version").length);
  expect(events.every(({ seq }) => stages.filter(({ from, to }) => seq >= from && seq <= to).length <= 1)).toBe(true);
});

test.each(all)("$name: what is drawn follows the order of the record", ({ events, detail }) => {
  for (const { made, findings, inputs, waits } of roundsOf(events, detail).flatMap((each) => each.stages)) {
    const first = Math.min(...made.map(({ seq }) => seq));
    // What still waits for a decision was proposed before, and going back is recorded after its files.
    expect(waits.some(({ to }) => to === null) || inputs.every(({ seq, kind }) => seq <= first || kind === "other")).toBe(true);
    expect(findings.every(({ seq }) => made.every((each) => each.seq < seq))).toBe(true);
  }
});

test.each(all)("$name: every check that failed is told, folded or not", ({ name, events }) => {
  const failed = new Set(events.filter((each) => each.type === "check.finished" && each.data["status"] === "failed").map((each) => each.data["check_id"]));
  expect(new Set(seen(name, { ...shut, older: true }).flatMap(({ stage }) => stage.findings.map((each) => each.check)))).toEqual(failed);
});

test("only an answer in one go is a sentence", () => expect(courses.filter(({ detail }) => isPlain(of(detail.id))).map(({ detail }) => detail.id)).toEqual(["went_answer"]));

test("a failure knows the version it passed on, and one that stayed is still there", () => {
  const [first, second] = of("went_research")[0]!.stages;
  expect(first!.findings.map((each) => each.passedOn)).toEqual([2, null, 2]);
  expect(second!.findings.map((each) => [each.still, each.passedOn])).toEqual([[true, null]]);
  expect(first!.checked).toBe(25 * 60);
});

test("a wait begins a stage, and says who ended it", () => {
  const { stages } = of("went_waits")[0]!;
  expect(stages.map((each) => each.waits[0]?.reason ?? "")).toEqual(["", "question", "approval", "approval"]);
  expect(stages.flatMap(({ waits }) => waits.map(({ by }) => by))).toEqual(["ليلى حداد", "Mara Lindqvist", "Mara Lindqvist"]);
});

test("decisions given together stand together, with the checks that came after them", () => {
  expect(of("went_waits")[0]!.stages.at(-1)).toMatchObject({ made: Array.from({ length: 6 }, () => ({ kind: "action" })), passed: 1 });
});

test("an instruction that nobody has read says so, and assistants are at work only while the job is", () => {
  const { events, detail } = known("went_now");
  const inputs = roundsOf(events, detail)[0]!.stages.flatMap((each) => each.inputs);
  expect(inputs.find(({ kind }) => kind === "said")).toMatchObject({ heard: { told: 3, read: 0 } });
  const doing = (then: typeof detail) => roundsOf(events, then)[0]!.stages.flatMap((each) => each.inputs).flatMap((each) => (each.kind === "read" ? each.readers : [])).filter((each) => each.doing !== "").length;
  expect(doing(detail)).toBe(3);
  expect(doing({ ...detail, outcome: known("went_answer").detail.outcome })).toBe(0);
});

test("an older round is one stage until it is opened, and tells all its versions", () => {
  expect(seen("went_rounds").map(({ stage }) => stage.made)).toMatchObject([[{ number: 8 }], [{ first: 9, number: 10 }], [{ number: 11 }], [{ number: 12 }], [{ number: 13 }]]);
  expect(drawn(of("went_rounds"), { ...shut, rounds: new Set([9]) }).parts[1]!.stages.length).toBe(2);
});

test("of twelve rounds seven are one line, and all are there once it is opened", () => {
  const rounds = of("went_rounds");
  expect(drawn(rounds, shut).older.map(({ number }) => number)).toEqual([1, 2, 3, 4, 5, 6, 7]);
  expect(drawn(rounds, { ...shut, older: true }).parts.length).toBe(12);
});

test("however often a person speaks, a round is its beginning, its end and what lies between, until it is opened", () => {
  expect(of("went_talk")[0]!.stages.length).toBe(9);
  expect(seen("went_talk").map(({ folded }) => folded)).toEqual([0, 7, 0]);
  expect(seen("went_talk")[1]!.stage.made).toMatchObject([{ first: 2, number: 8, before: 1 }]);
  expect(seen("went_talk", { ...shut, middles: new Set([1]) }).length).toBe(9);
  expect(seen("went_waits").every(({ folded }) => folded === 0)).toBe(true);
});

test("of a long list four are in view, those that matter first and in their order, and never one more", () => {
  expect(few([1, 2, 3, 4, 5])).toEqual([1, 2, 3, 4, 5]);
  expect(few([1, 2, 3, 4, 5, 6])).toEqual([1, 2, 3, 4]);
  expect(few([1, 2, 3, 4, 5, 6, 7], (each) => each > 5)).toEqual([1, 2, 6, 7]);
});

test("a check speaks of the version it looked at, also when somebody spoke in between", () => {
  const { events, detail } = known("went_research");
  const at = events.findIndex(({ type }) => type === "check.finished");
  const spoken: TraceEvent = { ...events[at]!, type: "limits.changed", actor: "Mara Lindqvist", data: {} };
  const [first, second] = roundsOf([...events.slice(0, at + 1), spoken, ...events.slice(at + 1)], detail)[0]!.stages;
  expect(first).toMatchObject({ made: [{ number: 1 }], passed: 2 });
  expect(second).toMatchObject({ made: [{ number: 2 }], inputs: [{ kind: "other", who: "Mara Lindqvist" }] });
});

test("a failure that somebody accepted stays a failure", () => {
  const { events, detail } = known("went_research");
  const failed = events.findIndex((each) => each.type === "check.finished" && each.data["status"] === "failed");
  const waived: TraceEvent = { ...events[failed]!, actor: "Mara Lindqvist", data: { ...events[failed]!.data, status: "waived" } };
  expect(roundsOf([...events.slice(0, failed + 1), waived], detail)[0]!.stages[0]!.findings).toMatchObject([{ acceptedBy: "Mara Lindqvist", passedOn: null }]);
});

test("a span of numbers is said as one says it", () =>
  expect([spanWords("Round", 1, 1), spanWords("Round", 1, 2), spanWords("Version", 2, 4)]).toEqual(["Round 1", "Rounds 1 and 2", "Versions 2 to 4"]));

test("a disagreement that was settled is told once", () => {
  const { events, detail } = known("went_research");
  const settled = events.flatMap((each) => (each.type === "conflict.found" ? [each, { ...each, seq: each.seq + 0.5, data: { ...each.data, resolved: true } }] : [each]));
  expect(roundsOf(settled, detail)[0]!.stages[0]!.inputs.filter(({ kind }) => kind === "disagreement")).toHaveLength(1);
});

test("a comparison that cuts the mark of a statement in two does not show the halves", () => {
  const spans = linesOf([{ kind: "same", before: "One ", after: "One " }, { kind: "changed", before: "pump.[^c1", after: "tap.[^c1" }, { kind: "same", before: "]", after: "]" }]).flatMap((each) => each.spans);
  expect(spans.map(({ text }) => text)).toEqual(["One ", "pump.", "tap."]);
});

test("the rule between two slides is no line of the work", () => {
  const text = "# One\n\n---\n\n# Two\n\n| a | b |\n|---|---|";
  expect(linesOf([{ kind: "same", before: text, after: text }]).map(({ spans }) => spans[0]!.text)).toEqual(["# One", "# Two", "| a | b |"]);
});

test("of a long program only the changed line and its neighbours are cut out", () => {
  const lines = linesOf([{ kind: "same", before: "", after: "a\n".repeat(900) }, { kind: "changed", before: "b", after: "c" }, { kind: "same", before: "", after: "\nd".repeat(900) }], true);
  expect(changedIn(lines, true).map(({ number }) => number)).toEqual([900, 901, 901, 902]);
});

test("a check of the whole job names no version, and still it passed", () => {
  const [first] = of("went_back")[0]!.stages;
  expect(first!.findings).toMatchObject([{ passedAt: expect.any(String), passedOn: null }]);
});

test("a pause breaks the line and is no word that somebody said", () => {
  const { stages } = of("went_back")[0]!;
  expect(stages[1]!.waits).toMatchObject([{ reason: "paused", by: "Mara Lindqvist" }]);
  expect(stages.flatMap((each) => each.inputs).map(({ kind }) => kind)).toEqual(["asked", "said"]);
  expect(stages.flatMap((each) => each.inputs)[1]).toMatchObject({ takenBack: { who: "Mara Lindqvist", at: expect.stringContaining("2026-12-01T09:06") } });
});

test("a pause that goes on is told where the line breaks off", () => {
  const { events, detail } = known("went_back");
  const at = events.findIndex(({ data }) => data["status"] === "paused");
  expect(roundsOf(events.slice(0, at + 1), detail)[0]!.stages.at(-1)!.waits).toEqual([{ reason: "paused", from: events[at]!.at, to: null, by: "Mara Lindqvist" }]);
});

test("a round begins with the words that open it, so what it went back to is its own", () => {
  const [, dropped, back] = of("went_back");
  expect(dropped!.stages.flatMap(({ made }) => made)).toMatchObject([{ number: 3 }, { number: 4 }]);
  // It says itself that somebody went back, and has no words that could be shown.
  expect(back!.stages[0]).toMatchObject({ made: [{ number: 5 }], inputs: [{ kind: "other", who: "Mara Lindqvist" }], passed: 1 });
});

test("what nobody answered was not assumed, and nobody gave it by stopping the job", () => {
  const last = of("went_back").at(-1)!.stages;
  expect(last.flatMap(({ inputs }) => inputs).at(-1)).toMatchObject({ kind: "unanswered", question: "Which day is the workshop cleaned?" });
  const { events, detail } = known("went_back");
  const stopped: TraceEvent = { ...events.at(-1)!, type: "job.status", actor: "Mara Lindqvist", data: { status: "cancelled", waiting_for: "" } };
  const waits = roundsOf([...events.slice(0, -3), stopped], detail).flatMap(({ stages }) => stages).flatMap((each) => each.waits);
  expect(waits.at(-1)).toMatchObject({ reason: "question", by: "" });
  // The end of a round ends its wait, also where nothing else says so.
  expect(last.flatMap((each) => each.waits)).toMatchObject([{ reason: "question", to: detail.finished_at, by: "" }]);
});

test("the next run of standing work is nobody who says something", () => {
  const { events, detail } = known("went_answer");
  const finish: TraceEvent = { ...events[1]!, type: "command.received", actor: "the next run", data: { command_id: "none", kind: "finish" } };
  expect(roundsOf([events[0]!, finish], detail)[0]!.stages.flatMap(({ inputs }) => inputs).map(({ kind }) => kind)).toEqual(["asked"]);
});

test("a label without words is not drawn", () => {
  const { events, detail } = known("went_answer");
  const gone = ["command.received", "question.answered", "material.added"].map((type): TraceEvent => ({ ...events[1]!, type, actor: "Mara Lindqvist", data: { letters: ["Z"] } }));
  expect(roundsOf([events[0]!, ...gone], detail)[0]!.stages.flatMap(({ inputs }) => inputs).map(({ kind }) => kind)).toEqual(["asked"]);
});

test("nobody checks while a job rests", () => {
  const { events, detail } = known("went_answer");
  const at = (minute: number, type: string, data: TraceEvent["data"]): TraceEvent => ({ ...events[1]!, type, data, seq: 10 + minute, at: new Date(Date.parse(events[0]!.at) + minute * 60_000).toISOString() });
  const told = [events[0]!, at(1, "job.phase", { phase: "check" }), at(3, "job.status", { status: "waiting", waiting_for: "limit" }), at(603, "job.status", { status: "queued", waiting_for: "" }), at(604, "job.phase", { phase: "work" })];
  expect(roundsOf(told, detail)[0]!.stages.reduce((sum, { checked }) => sum + checked, 0)).toBe(3 * 60);
});

test("what passed in a folded round is told, whatever came after the checks", () => {
  const { stages } = drawn(of("went_back"), shut).parts[1]!;
  expect(stages).toMatchObject([{ stage: { passed: 1 } }]);
});

test("an action that nobody decided in time is told", () => {
  const { events, detail } = known("went_waits");
  const decided = events.findIndex(({ type }) => type === "action.decided");
  const late: TraceEvent = { ...events[decided]!, type: "action.voided", actor: "engine", data: { ...events[decided]!.data, status: "expired" } };
  expect(roundsOf([...events.slice(0, decided), late], detail)[0]!.stages.flatMap(({ made }) => made).filter(({ kind }) => kind === "action")).toHaveLength(1);
});

test("a line that is gone has no number, so those after it keep theirs", () => {
  const lines = linesOf([{ kind: "same", before: "a\n", after: "a\n" }, { kind: "removed", before: "b\n\nc\n", after: "" }, { kind: "same", before: "d\ne", after: "d\ne" }], true);
  expect(lines.map(({ number, isChanged }) => [number, isChanged])).toEqual([[1, false], [2, true], [2, true], [2, false], [3, false]]);
  expect(sizeOf(lines)).toEqual({ changed: 2, total: 5 });
});

test("a table and a list are read without their marks", () => {
  const marked = ["| Kiln | Members |", "- Wear goggles", "## Rules", "See [the act](https://law.example/9).", "C # is a key"];
  expect(marked.map((text) => readable([{ text, as: "same" }])[0]!.text)).toEqual(["Kiln\u2003Members\u2003", "Wear goggles", "Rules", "See the act.", "C # is a key"]);
});

test("what could not be checked is named, and only where that was the last word on it", () => {
  const { stages } = of("went_short")[0]!;
  expect(stages.map(({ notMade }) => notMade.map(({ name }) => name)).filter((each) => each.length > 0)).toEqual([["Every resident can read it"]]);
  expect(stages[1]!.notMade).toHaveLength(1);
});

test("a requirement is told in the words of its line, not by its number", () => {
  const { events, detail } = known("went_short");
  const brief = { ...detail.brief, clauses: [{ ...jobs.flatMap((each) => each.detail.brief.clauses)[0]!, id: "cl_x", text: "The residents can read it." }] };
  const numbered = events.map((each) => (each.data["status"] === "could_not_run" ? { ...each, data: { ...each.data, name: "Requirement 1", clause_id: "cl_x" } } : each));
  expect(roundsOf(numbered, { ...detail, brief })[0]!.stages.flatMap(({ notMade }) => notMade)).toMatchObject([{ name: "The residents can read it." }]);
});

test("a failure names the file it was found in", () => {
  const { detail } = known("went_short");
  expect(of("went_short")[0]!.stages[0]!.findings).toMatchObject([{ deliverable: detail.deliverables.find(({ title }) => title === "Shops")!.id }]);
});

test("a version is unchecked only when no check ran while it was the newest, wherever that check is drawn", () => {
  const checked = [of("went_short"), of("went_waits")].map((rounds) => rounds.flatMap(({ stages }) => stages).flatMap(({ made }) => made).flatMap((each) => (each.kind === "version" ? [each.isChecked] : [])));
  // The last order was checked after other things had been done outside.
  expect(checked).toEqual([[true, true, true, false], [false, true]]);
});

test("a settled disagreement says how, and an open one does not", () => {
  const settled = [of("went_short"), of("went_research")].map((rounds) => rounds[0]!.stages.flatMap(({ inputs }) => inputs).flatMap((each) => (each.kind === "disagreement" ? [each.settled] : [])));
  expect(settled).toEqual([["The later plan replaces the earlier one."], [""]]);
});
