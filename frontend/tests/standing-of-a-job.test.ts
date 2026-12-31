import { describe, expect, it } from "vitest";
import type { Check, CheckStatus, JobDetail } from "@/api/contract";
import type { State } from "@/components/StandMark";
import { hasEnded } from "@/lib/words";
import type { HeadFacts } from "@/views/job/headline";
import { headlineOf, isAwayLong, obstacleWords, stepOf } from "@/views/job/headline";
import { ownFailures, readsLater, standingOf, tallyOf, unreadOf } from "@/views/job/brief/standing";
import { foundIn, reachedOf } from "@/views/job/bench/FoundSoFar";
import { faultsIn, saidAbout } from "@/views/job/sheet/notes";
import { askOf } from "@/views/desk/needs/QuestionNeed";
import { STORY_NOW } from "../fixtures/clock.ts";
import { ME, question } from "../fixtures/build.ts";
import type { JobFixture } from "../fixtures/build.ts";
import { attentionOf, made, moments, standingJobs } from "../fixtures/jobs/standing.ts";

const now = Date.parse(STORY_NOW);
const linesOf = (detail: JobDetail, digest = detail.outcome?.digest ?? null) =>
  detail.brief.clauses.filter(({ active }) => active).map((clause) => standingOf(detail, clause, { me: detail.requested_by, mayAct: true, digest }));
const states = (detail: JobDetail) => linesOf(detail).map(({ state }) => state).join(" ");
const says = (detail: JobDetail) => linesOf(detail).map(({ says: said }) => said.map(({ words }) => words));
const sum = (detail: JobDetail) => tallyOf(linesOf(detail), hasEnded(detail)).map(({ words }) => words);

const facts = ({ detail: job, drafting }: JobFixture, more: Partial<HeadFacts> = {}): HeadFacts => ({
  job,
  live: drafting ? { text: drafting.text, deliverableId: drafting.deliverableId, strandId: null } : null,
  now,
  stoppedSince: null,
  items: attentionOf(job),
  mayAct: true,
  ...more,
});
const line = (job: JobFixture, more: Partial<HeadFacts> = {}) => {
  const { how, needs, rest } = headlineOf(facts(job, more));
  return [how, needs, rest].filter(Boolean).join(" ");
};
const but = (job: JobFixture, more: Partial<JobDetail>): JobFixture => ({ ...job, detail: { ...job.detail, ...more } });
const allChecks = (job: JobFixture, change: Partial<Check>) => but(job, { checks: job.detail.checks.map((check) => ({ ...check, ...change })) });

describe("how each line stands", () => {
  it.each<[keyof typeof moments, string]>([
    ["research", "now open now now open you"],
    ["codeRepair", "met met wrong"],
    ["letter", "written written written you"],
    ["oneLine", ""],
    ["stuck", "open open"],
    ["fourteen", "met met met met wrong met met now now now now written written written"],
    ["later", "met met met open open"],
    ["corrected", "written open written written written you open"],
    ["given", ""],
    ["asks", "open open open open you"],
    ["second", "met met now written written"],
    ["picture", "now now now none"],
    ["paused", "written written written"],
    ["away", "written written written written"],
  ])("%s", (name, expected) => expect(states(moments[name].detail)).toBe(expected));

  it("has one mark for whatever the present version was not checked for", () => {
    const { codeRepair } = moments;
    const edited = but(codeRepair, { checks: codeRepair.detail.checks.map((check) => ({ ...check, status: "stale", was: check.status })) }).detail;
    expect(states(edited)).toBe("written written written");
    expect(says(edited)).toEqual([[], [], ["Not met before the last change"]]);
  });

  it("says what a mark cannot say", () => {
    const { codeRepair, corrected, research, picture } = moments;
    expect(states(allChecks(codeRepair, { status: "waived", waived_by: "Mara Lindqvist" }).detail)).toBe("met met met");
    expect(says(allChecks(codeRepair, { status: "waived", waived_by: "Mara Lindqvist" }).detail)[0]).toEqual(["Accepted by you"]);
    expect(says(allChecks(codeRepair, { status: "waived", waived_by: "Jun" }).detail)[0]).toEqual(["Accepted by Jun"]);
    const unmade = allChecks(codeRepair, { status: "could_not_run", summary: "The sandbox was away." }).detail;
    expect(states(unmade)).toBe("written written written");
    expect(says(unmade)[0]).toEqual(["Could not be checked. The sandbox was away. Dobby tries it again."]);
    // What two readings did not agree on is not looked at again, and neither is anything in a job that stands.
    expect(says(allChecks(codeRepair, { status: "could_not_run", summary: "", judged_again: true }).detail)[0]).toEqual(["Could not be checked."]);
    expect(says({ ...unmade, status: "paused" })[0]).toEqual(["Could not be checked. The sandbox was away."]);
    expect(says(corrected.detail)[1]).toEqual(["You changed this. It is not in the work yet."]);
    expect(says(corrected.detail)[6]).toEqual(["You added this. It is not in the work yet."]);
    expect(says(research.detail)[2]).toEqual([]);
    expect(says(research.detail)[1]).toEqual(["Looked into, not used yet"]);
    expect(sum(picture.detail)).toContain("1 needs no check");
  });

  it("names whoever changed it, when that is somebody else", () => {
    const { detail } = moments.corrected;
    const second = detail.brief.clauses[1]!;
    expect(standingOf(detail, second, { me: "Jun", mayAct: true, digest: null }).says[0]?.words).toBe("Mara Lindqvist changed this. It is not in the work yet.");
  });

  it("shows nobody at work in a job that stands still", () => {
    const still = but(moments.research, { status: "paused" }).detail;
    expect(states(still)).toBe("open open open open open you");
    expect(stepOf(still, false, "Reading")).toBe("");
  });

  it("is decided by the worst of several checks", () => {
    const { detail } = moments.codeRepair;
    const first = detail.checks.find((check) => check.clause_id !== null);
    const twice = { ...detail, checks: [...detail.checks, { ...first!, id: "chk_more", status: "failed" as const, summary: "One day is missing." }] };
    expect(standingOf(twice, detail.brief.clauses[0]!, { me: ME, mayAct: true, digest: null })).toMatchObject({ state: "wrong", says: [{ words: "One day is missing." }] });
  });

  it("is what somebody accepted, once they have, and nothing that Dobby still repairs", () => {
    const { detail } = moments.codeRepair;
    const accepted: JobDetail = { ...detail, checks: detail.checks.map((check): Check => (check.status === "failed" ? { ...check, accepted_in: 1 } : check)) };
    expect(says(accepted)[2]).toEqual(["As you decided"]);
    expect(line(but(moments.codeRepair, accepted))).not.toMatch(/repair|working on what/);
  });

  it("says beside another mark that an assistant is on it, and not by a name that would read as a thing", () => {
    const { detail } = moments.research;
    const third = detail.brief.clauses[2]!;
    const failed = { ...detail, checks: [{ ...moments.codeRepair.detail.checks[0]!, clause_id: third.id, status: "failed" as const, summary: "Graz is missing.", accepted_in: null }] };
    expect(says(failed)[2]).toEqual(["Graz is missing.", "Two assistants are on it"]);
  });
});

describe("no mark says more than the record knows", () => {
  it("has nobody at work on a line whose assistant only waits for its turn", () => {
    const { detail } = moments.research;
    const waiting = { ...detail, strands: detail.strands.map((strand) => (strand.role === "lead" ? strand : { ...strand, status: "waiting" as const })) };
    expect(states(waiting)).toBe("open open open open open you");
    expect(says(waiting).flat().join(" ")).not.toContain("on it");
    expect(line(but(moments.research, waiting))).toContain("Dobby is at work.");
  });

  it("checks nothing in a job that does not run, whatever a check was doing when it stopped", () => {
    for (const status of ["paused", "queued", "waiting", "partial"] as const) {
      const still = but(moments.fourteen, { status }).detail;
      expect(states(still)).not.toContain("now");
      expect(sum(still).join()).not.toContain("being");
    }
  });

  it("takes what is to be sent as made, where no file was promised, and only there", () => {
    const letter = but(moments.letter, { deliverables: [] });
    expect(states(letter.detail)).toBe("written written written you");
    expect(line(letter)).toBe("Two things need you. Nothing goes on until you answer.");
    const withdrawn = but(letter, { actions: letter.detail.actions.map((action) => ({ ...action, status: "denied" as const })) });
    expect(states(withdrawn.detail)).toBe("open open open you");
    const promised = but(letter, { deliverables: moments.letter.detail.deliverables.map((file) => ({ ...file, current_version: 0, versions: [] })) });
    expect(states(promised.detail)).toBe("open open open you");
  });

  it("does not say of a line whose check is still to be planned that Dobby leaves it alone", () => {
    const { detail } = moments.codeRepair;
    const unplanned = { ...detail, checks: detail.checks.filter(({ clause_id: id }) => id !== detail.brief.clauses[0]!.id) };
    expect(states(unplanned)).toBe("written met wrong");
    expect(sum(unplanned).join()).not.toMatch(/needs? no check/);
  });

  it("promises a repair only of what the engine repairs", () => {
    expect(line(allChecks(moments.codeRepair, { required: false }))).not.toMatch(/repair|working on what/);
  });

  it("says when words are read: at once by a job that waits, later by one that is paused", () => {
    expect(readsLater({ status: "waiting" })).toBe("Dobby reads it next.");
    expect(readsLater({ status: "paused" })).toBe("Dobby reads it when it goes on.");
  });
});

describe("the sum", () => {
  it("has a word for every mark", () => {
    expect(sum(moments.fourteen.detail)).toEqual(["1 not met", "4 being checked", "6 met", "3 not checked yet"]);
    expect(sum(moments.research.detail)).toEqual(["1 with a question", "3 being looked into", "2 still to come"]);
    expect(sum(moments.away.detail)).toEqual(["4 not checked yet"]);
  });

  it("counts words that nobody has read yet as still to come", () => {
    const lines = linesOf(moments.corrected.detail);
    expect(tallyOf(lines, false, 1).at(-1)?.words).toBe(`${lines.filter(({ state }) => state === "open").length + 1} still to come`);
    expect(tallyOf([], false, 1)).toEqual([{ state: "open", words: "1 still to come" }]);
  });

  it("adds up to the marks in the list, whatever the record holds", () => {
    let seed = 7;
    const pick = <T>(from: readonly T[]): T => {
      seed = (seed * 48_271) % 2_147_483_647;
      return from[seed % from.length]!;
    };
    const every: readonly CheckStatus[] = ["passed", "failed", "running", "not_run", "stale", "waived", "could_not_run"];
    for (let round = 0; round < 300; round += 1) {
      const { detail } = pick(standingJobs);
      const job: JobDetail = { ...detail, status: pick(["queued", "running", "waiting", "paused", "partial"]), checks: detail.checks.map((check) => ({ ...check, status: pick(every), was: pick([null, "passed", "failed"]) })) };
      const lines = linesOf(job, null);
      const words = tallyOf(lines);
      expect(words.reduce((total, each) => total + Number.parseInt(each.words, 10), 0)).toBe(lines.length);
      expect(new Set(words.map(({ state }) => state))).toEqual(new Set<State>(lines.map(({ state }) => state)));
    }
  });
});

describe("the line under the title", () => {
  it.each<[string, JobFixture, string]>([
    ["read", moments.given, "Dobby is reading what you asked for, and makes numbered lines of it. Nothing for you to do."],
    ["with assistants", moments.research, "Three assistants are at work. Nothing is made yet. One question for you. Dobby goes on meanwhile."],
    ["alone, with nothing made", made.workbook, "Dobby is at work. Nothing is made yet. Nothing for you to do."],
    ["writing the first version", made.page, "The first version is being made now. Nothing for you to do."],
    ["writing the next version", made.pictureAgain, "A new version is being made now. Nothing for you to do."],
    ["answering", moments.oneLine, "The answer is being written now. Nothing for you to do."],
    ["with two questions", moments.asks, "The first version is being made now. Two questions for you. Dobby goes on meanwhile."],
    ["checking", moments.fourteen, "The draft is being checked now. After that Dobby tries to repair what is not met. Nothing for you to do."],
    ["repairing", moments.codeRepair, "Dobby is working on what is not met. Nothing for you to do."],
    ["a later round", moments.later, "Dobby is working on a new version. What you see is the one before it. Nothing for you to do."],
    ["a first version", moments.corrected, "There is a first version, not checked yet. One question for you. Dobby goes on meanwhile."],
    ["stuck", moments.stuck, "Dobby is stuck: nothing new for 7 minutes. Nothing is made yet. You can help."],
    ["without a model", moments.away, "The model does not answer. Dobby tries again at 10:42. Nothing for you to do."],
    ["without a model for long", made.awayLong, "The model does not answer. Dobby tries again at 10:49. You can help."],
    ["without a sandbox", made.sandboxShort, "The place where Dobby runs programs does not answer. Dobby tries again at 10:42. Dobby tries to repair what is not met. Nothing for you to do."],
    ["waiting for its turn", but(moments.stuck, { status: "queued", stall: null }), "It waits for its turn. Nothing is made yet. Nothing for you to do."],
    ["waiting for a yes", moments.letter, "Two things need you. Nothing goes on until you answer."],
    ["waiting for a day", made.day, "Nothing is made yet. It goes on by itself tomorrow. You can help."],
    ["paused", moments.paused, "Jun paused it at 17:31 on 29 December. It stays paused until somebody presses Go on."],
    ["paused, with a question", but(moments.asks, { status: "paused", commands: moments.paused.detail.commands }), "Jun paused it at 17:31 on 29 December. Nothing is made yet. Two questions for you. Answer them, then press Go on."],
    ["after faults", made.faults, "Dobby stopped this job after five faults. Nothing is made yet. One thing needs you. Nothing goes on until you answer."],
  ])("of a job %s", (_, job, expected) => {
    // The story of the paused one is moved to another day with it.
    const words = line(job).replace(/paused it .*?\. /, "paused it at 17:31 on 29 December. ");
    expect(words).toBe(expected);
  });

  it("says whose result it is in a later round, also when a line of it failed", () => {
    const { later } = moments;
    const [one, ...others] = later.detail.checks;
    const failed = but(later, { checks: [{ ...one!, status: "failed", required: true, accepted_in: null, judged_again: false }, ...others] });
    expect(line(failed)).toBe("Dobby is working on a new version. What you see is the one before it. Nothing for you to do.");
  });

  it("says that a change is why it is checked again", () => {
    const { fourteen } = moments;
    const [first, ...others] = fourteen.detail.checks.filter(({ clause_id: id }) => id !== null);
    const changed = but(fourteen, { checks: [{ ...first!, status: "stale", was: "passed" }, ...others] });
    expect(line(changed)).toMatch(/^The draft is being checked again after a change\. After that Dobby tries/);
  });

  it("asks whoever may answer to do so before going on, and nobody else", () => {
    const paused = but(moments.asks, { status: "paused", commands: moments.paused.detail.commands });
    const items = attentionOf(paused.detail).map((item) => ({ ...item, may_answer: false }));
    expect(line(paused, { items, mayAct: false })).toContain("It stays paused until somebody presses Go on.");
  });

  it("goes on saying what is away while Dobby tries it again", () => {
    const again = but(made.awayLong, { status: "running", away: null });
    expect(line(again, { items: attentionOf(made.awayLong.detail) })).toBe("Heron Large has not answered for a while. Dobby goes on trying. You can help.");
  });

  it("does not take an old pause of a person for the reason why Dobby stopped", () => {
    const pause = moments.paused.detail.commands.find(({ kind }) => kind === "pause")!;
    const faults = but(made.faults, { commands: [pause, { ...pause, id: "cmd_on", kind: "resume" }] });
    // Somebody without rights has nothing about it on the desk.
    expect(line(faults, { items: [], mayAct: false })).toMatch(/^Something went wrong inside Dobby\. It was tried 5 times/);
    expect(line(faults, { items: [] })).not.toContain(pause.by);
  });

  it("does not ask somebody who may change the job, and not approve what it sends", () => {
    expect(line(but(moments.letter, { questions: [] }), { items: [] })).toBe("There is a draft, not checked yet. It waits for somebody who may decide.");
  });

  it("does not call made what is only checked", () => {
    expect(line(but(made.workbook, { phase: "check" }))).toBe("Being checked now. Nothing is made yet. Nothing for you to do.");
  });

  it("says that all of Dobby stands still, and nothing about who is needed", () => {
    expect(line(moments.research, { stoppedSince: "2026-12-30T09:01:00Z" })).toBe("Stands still since 09:01.");
  });

  it("says after a change that Dobby checks again", () => {
    const { codeRepair } = moments;
    expect(line(allChecks(codeRepair, { status: "stale", was: "passed" }))).toBe("Changed since it was checked. Dobby checks it again when it has finished. Nothing for you to do.");
    const again = codeRepair.detail.deliverables.map((file) => ({ ...file, current_version: 2, versions: [...file.versions, { ...file.versions[0]!, number: 2 }] }));
    expect(line(allChecks(but(codeRepair, { deliverables: again }), { status: "not_run" }))).toContain("Dobby is still at it. This version is not checked yet.");
  });

  it("never says of a job that stands that there is nothing to do, or that it goes on", () => {
    for (const job of standingJobs) {
      for (const status of ["waiting", "paused"] as const) {
        for (const mayAct of [true, false]) {
          for (const items of [[], [{ kind: "limit", text: "Give it more, or let it finish?", may_answer: mayAct }]]) {
            expect(line(but(job, { status, away: null }), { mayAct, items })).not.toMatch(/Nothing for you|meanwhile/);
          }
        }
      }
    }
  });

  it("never says that a job is at work while it is stuck", () => {
    for (const phase of ["work", "check"] as const) expect(line(but(moments.stuck, { phase }))).not.toContain("at work");
  });

  it("names who decides, for somebody who may not", () => {
    const { letter } = moments;
    expect(line(but(letter, { may_answer: ["Mara Lindqvist", "Jun"] }), { mayAct: false, items: [] })).toBe("There is a draft, not checked yet. It waits for Mara Lindqvist or Jun.");
    expect(line(moments.stuck, { mayAct: false })).toBe("Dobby is stuck: nothing new for 7 minutes. Nothing is made yet.");
  });
});

it("counts something as away for long after half an hour", () => {
  expect([moments.away, made.awayLong, made.sandboxLong, made.sandboxShort].map(({ detail }) => isAwayLong(detail, now))).toEqual([false, true, true, false]);
});

it("shows the step only where nothing else shows what is done", () => {
  expect(stepOf(moments.corrected.detail, false, undefined)).toBe("Opening ausflugsschiff.example/barrierefrei");
  expect(stepOf(moments.corrected.detail, false, "Reading the plan")).toBe("Reading the plan");
  expect(stepOf(moments.corrected.detail, true, "Reading the plan")).toBe("");
  expect(stepOf(moments.research.detail, false, "Waiting for its assistants")).toBe("");
  expect(stepOf(moments.fourteen.detail, false, "Checking")).toBe("");
});

it("tells what is in the way without the name of a tool", () => {
  expect(obstacleWords("The same step (search_web) keeps giving the same result.")).toBe("Searching the web keeps giving the same result.");
  expect(obstacleWords("The same step (weigh_options) keeps giving the same result.")).toBe("The same step keeps giving the same result.");
  expect(obstacleWords("The work goes round in a circle of 3 steps (open_page, cite).")).toBe("The work goes round in a circle of 3 steps.");
  expect(obstacleWords("12 steps have produced nothing new.")).toBe("12 steps have produced nothing new.");
});

describe("what is told beside the list", () => {
  it("is words that nobody has read, and own checks that failed", () => {
    expect(unreadOf(moments.corrected.detail).map(({ text }) => text)).toEqual(["And Ayşe is vegan."]);
    const failed = but(moments.codeRepair, { checks: moments.codeRepair.detail.checks.map((check) => (check.clause_id === null ? { ...check, status: "failed" } : check)) }).detail;
    expect(ownFailures(failed).length).toBeGreaterThan(0);
    expect(ownFailures({ ...failed, status: "partial" })).toEqual([]);
  });

  it("is what was reached, as long as nothing newer can be seen", () => {
    expect(reachedOf(moments.research.detail)).toBe("Eleven cities have evaluated what they did. Five of them say what it cost.");
    const { milestones } = moments.research.detail;
    expect(reachedOf({ ...moments.corrected.detail, milestones })).toBe("");
  });

  it("is only what no file uses, once there is one", () => {
    expect(foundIn(moments.away.detail).rest.every(({ deliverable_ids: used }) => used.length === 0)).toBe(true);
    expect(foundIn(moments.research.detail).team.map(({ status }) => status)).toEqual(["running", "running", "running", "done", "done"]);
  });
});

it("puts what was said at the words that still stand, until a newer version comes", () => {
  const { detail, contents } = moments.corrected;
  const [file] = detail.deliverables;
  const text = contents[0]!.text!;
  const { spots, looks } = saidAbout(detail, file!.id, file!.versions[0]!, text);
  expect(spots.map(({ start, end }) => text.slice(start, end))).toEqual(["10:00 to 13:00 canoe tour."]);
  expect(looks.get(spots[0]!.key)).toMatchObject({ note: "Two of us are in wheelchairs, so no canoes. The boat has to have a ramp.", became: "Dobby has read it. This text is from before.", by: "person" });
  expect(saidAbout(detail, file!.id, { created_at: STORY_NOW }, text).spots).toEqual([]);
  expect(saidAbout(detail, file!.id, file!.versions[0]!, "13:30 lunch.").spots).toEqual([]);
  // A passage selected on the page has none of the marks that stand between its words in the file.
  expect(saidAbout(detail, file!.id, file!.versions[0]!, "10:00 to **13:00**[^c1] canoe tour.").spots).toHaveLength(1);
});

const where = (content: string, label = "Where"): Check["proofs"] => [{ label, kind: "text", content, deliverable_id: null, version: null, page: null }];

it("marks the words that a check quoted, with the line they fail, and nothing that was accepted", () => {
  const { detail, contents } = moments.corrected;
  const [file] = detail.deliverables;
  const text = contents[0]!.text!;
  const clause = detail.brief.clauses[2]!;
  const failed: Check = { ...detail.checks[0]!, id: "chk_f", clause_id: clause.id, deliverable_id: null, required: true, status: "failed", accepted_in: null, proofs: where("10:00 to 13:00 canoe tour.") };
  const at = (check: Partial<Check>) => faultsIn({ brief: detail.brief, checks: [{ ...failed, ...check }] }, file!.id, text);
  const { spots, looks } = at({});
  expect(spots.map(({ start, end }) => text.slice(start, end))).toEqual(["10:00 to 13:00 canoe tour."]);
  expect(looks.get(spots[0]!.key)).toEqual({ wrong: true, note: `Line ${clause.number} is not met.`, by: "check" });
  const own = at({ clause_id: null, proofs: where("It is too long.", "“10:00 to 13:00 canoe tour.”") });
  expect(own.spots).toHaveLength(1);
  expect([...own.looks.values()][0]?.note).toBe("Not right yet.");
  for (const none of [{ accepted_in: 1 }, { status: "passed" as const }, { required: false }, { deliverable_id: "dlv_other" }, { proofs: where("Not in the text at all.") }]) expect(at(none).spots).toEqual([]);
});

const labels = (assumption: string, options: string[]) => askOf({ ...question(1, "From when?"), assumption, options }).answers.map(({ label }) => label);

describe("the answers to a question", () => {
  it("leave out the one that says no more than the assumption", () => {
    expect(labels("Covers the last ten years", ["The last ten years", "The last five years"])).toEqual(["Covers the last ten years", "The last five years"]);
    expect(labels("Yes.", ["Yes", "No"])).toEqual(["Yes", "No"]);
  });
  it("are a yes to the assumption where there is nothing else to choose", () => {
    const { answers } = askOf({ ...question(1, "Who gets it?"), assumption: "Goes to J. Okafor", options: [] });
    expect(answers.map(({ label, follows }) => [label, follows])).toEqual([["That is right", "Goes to J. Okafor"]]);
  });
  it("keep every one that says something else", () => {
    expect(labels("Edinburgh and Glasgow", ["Edinburgh", "Glasgow"])).toEqual(["Edinburgh and Glasgow", "Edinburgh", "Glasgow"]);
    expect(labels("Does not include the appendix", ["Include the appendix"])).toEqual(["Does not include the appendix", "Include the appendix"]);
    expect(labels("", ["Two", "Four"])).toEqual(["Two", "Four"]);
  });
});
