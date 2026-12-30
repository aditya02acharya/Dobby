import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { conclusionWords, progressWords, worthTrying } from "@/views/learning/lessons/trial";
import { endOfDay, lastDay } from "@/views/learning/memory/until";
import { appliesWords, untilWords, usesWords } from "@/views/learning/memory/words";
import { caseWords, inUseWords, isChanged, isTool, promptsOf, rejectedOf, scoreWords, standingWords, trialsOf } from "@/views/learning/prompts/versions";
import { Intervals } from "@/views/learning/record/Intervals";
import { improverRows, openingWords, workRows } from "@/views/learning/record/rates";
import { STORY_NOW } from "../fixtures/clock.ts";
import { emptyReport, memories, newTrial, prompts, promptTrials, report } from "../fixtures/learning.ts";

const nameOf = (ref: string) => (ref.endsWith("heron-large") ? "Heron Large" : ref);

describe("a memory in words", () => {
  it("says when it is used, and never that it caused a result", () => {
    expect(appliesWords({ applies_to: " slides,, board paper " })).toBe("For jobs that make or mention: slides, board paper.");
    expect(appliesWords({ applies_to: "" })).toBe("For every job.");
    expect(usesWords({ uses: 0, helped: 0 })).toBe("Not used yet.");
    expect(usesWords({ uses: 1, helped: 0 })).toBe("Used in one job, which has not come out right.");
    expect(usesWords({ uses: 6, helped: 5 })).toBe("Used in 6 jobs, and so far 5 of them came out right.");
    expect(usesWords({ uses: 2, helped: 0 })).toBe("Used in 2 jobs, and so far none of them came out right.");
  });

  it("holds to the end of its last day", () => {
    const end = endOfDay("2027-03-28")!;
    expect(lastDay(end)).toBe("2027-03-28");
    expect([endOfDay(""), lastDay(null)]).toEqual([null, ""]);
    expect(untilWords({ expires_at: end }, Date.parse(STORY_NOW))).toBe("Until 28 March 2027.");
    expect(untilWords({ expires_at: end }, Date.parse("2027-03-29T09:00:00Z"))).toBe("Ended on 28 March.");
  });
});

const trialOf = (id: string) => memories.find((each) => each.id === id)!.trial!;

describe("a trial", () => {
  it("is worth another go only while nothing is settled", () => {
    expect(["me_offer", "me_early", "me_bullets", "me_scans", "me_dates"].map((id) => [conclusionWords(trialOf(id)), worthTrying(trialOf(id))])).toEqual([
      ["It did better", false],
      ["It did worse", false],
      ["Too little evidence", true],
      ["The trial stopped", true],
      ["It is being tried", false],
    ]);
    expect(worthTrying(null)).toBe(true);
    expect(worthTrying(newTrial("me_offer", STORY_NOW))).toBe(false);
  });

  it("says how far it is, as far as the server knows", () => {
    expect(progressWords(trialOf("me_dates"))).toBe("5 of 12 tasks done, 2 better and 0 worse.");
    expect(progressWords(newTrial("me_offer", STORY_NOW))).toBe("None of its 12 tasks is done yet.");
    expect(progressWords({ ...trialOf("me_dates"), planned: 0 })).toBe("5 tasks done, 2 better and 0 worse.");
  });
});

describe("prompts", () => {
  const all = promptsOf(prompts);
  const [lead, guided, triage] = all;

  it("group the versions under what Dobby came with", () => {
    expect(all.map((each) => each.name)).toEqual([...new Set(prompts.map((each) => each.name))]);
    expect(lead!.others.map((each) => each.version)).toEqual(["tom-2", "1.a41f"]);
    expect(guided!.purpose).toContain("“lead”");
    expect(all.filter(isTool).map((each) => each.name)).toEqual(["tool.cite", "tool.search_web"]);
  });

  it("say what is in use, for all models and for one", () => {
    expect(inUseWords(lead!, () => "Harrier 9B")).toBe("In use: version 1.a41f and version tom-2 with Harrier 9B.");
    expect(inUseWords(triage!, nameOf)).toBe("In use: the words that Dobby came with.");
    expect([isChanged(lead!), isChanged(triage!)]).toEqual([true, false]);
    expect([lead, guided, triage].map((each) => standingWords(each!))).toEqual(["lead, changed since Dobby came", "lead.guided", "triage, with other versions"]);
  });

  it("keep apart what was tried with a version and what was tried and dropped", () => {
    const [trial] = trialsOf(lead!.others[1]!, promptTrials);
    expect(caseWords(trial!, nameOf)).toBe("Of 60 cases, 9 went better, 2 worse and 49 the same, with Heron Large.");
    expect(rejectedOf(lead!, promptTrials).map((each) => each.version)).toEqual(["1.c07d"]);
    expect([trialsOf(lead!.shipped, promptTrials), rejectedOf(guided!, promptTrials)]).toEqual([[], []]);
  });

  it("give a score with what it was measured against", () => {
    expect(scoreWords(lead!.others[1]!)).toBe("Scored 81 of 100, against 74 for the words before it, on 60 cases.");
    expect(scoreWords(lead!.shipped)).toBeNull();
  });
});

describe("the track record", () => {
  it("opens with a rate only when there is enough to give one", () => {
    expect(openingWords(report)).toBe(
      "People judged 71 finished jobs. Of these, 58 were complete and right, which is 82%. With this many jobs, the true rate is probably between 71% and 89%.",
    );
    const few = { ...report, verified_completion: [{ ...report.verified_completion[0]!, successes: 1, total: 4, low: null, high: null, enough: false }] };
    expect(openingWords(few)).toBe("People judged 4 finished jobs. Of these, 1 was complete and right. That is too little evidence for a rate.");
    expect(openingWords(emptyReport)).toContain("Nobody has judged a finished job yet");
  });

  it("names each rate by what the server says it is of", () => {
    expect(workRows(report.verified_completion, nameOf).slice(0, 5).map(({ name, within }) => [name, within])).toEqual([
      ["All work", false],
      ["Heron Large", false],
      ["Answer", true],
      ["Document", true],
      ["Workbook", true],
    ]);
    expect(improverRows(report.improver).map((each) => each.name)).toEqual([
      "Version 1, lessons from real jobs",
      "Version 1, same problems for every version",
      "Version 2, same problems for every version",
    ]);
  });

  it("draws no dot for too few results", () => {
    render(<Intervals label="Rates" of="Work" counted="Right" rows={workRows(report.verified_completion, nameOf)} />);
    expect(screen.getByRole("row", { name: /All work/ }).textContent).toBe("All work58 of 7171% to 89%");
    const slides = screen.getByRole("row", { name: /Slides/ });
    expect(slides.textContent).toBe("SlidesToo little evidence4 of 5None");
    expect(slides.querySelector("[style]")).toBeNull();
  });
});
