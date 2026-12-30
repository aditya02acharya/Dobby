import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keptWords } from "@/views/job/brief/standing";
import { conclusionWords, progressWords } from "@/views/setup/kept/trial";
import { forWords, unusedWords } from "@/views/setup/kept/words";
import { caseWords, inUseWords, isChanged, isTool, promptsOf, rejectedOf, scoreWords, standingWords, trialsOf } from "@/views/setup/models/prompts/versions";
import { Intervals } from "@/views/setup/models/record/Intervals";
import { openingWords, workRows } from "@/views/setup/models/record/rates";
import { STORY_NOW } from "../fixtures/clock.ts";
import { emptyReport, kept, newTrial, prompts, promptTrials, report } from "../fixtures/learning.ts";

const nameOf = (ref: string) => (ref.endsWith("heron-large") ? "Heron Large" : ref);

describe("a kept sentence", () => {
  it("says what is unusual about it, and nothing about most", () => {
    expect(forWords({ about: "result", kinds: [] })).toBe("");
    expect(forWords({ about: "method", kinds: ["slides", "spreadsheet"] })).toBe("Only for: Slides and Workbook. About how Dobby works.");
  });

  it("is said to be unused only when that has lasted", () => {
    const now = Date.parse(STORY_NOW);
    expect(unusedWords({ last_used_at: "2026-12-01T10:00:00Z", created_at: "2025-01-01T10:00:00Z" }, now)).toBeNull();
    expect(unusedWords({ last_used_at: null, created_at: "2026-12-01T10:00:00Z" }, now)).toBeNull();
    expect(unusedWords({ last_used_at: "2026-05-04T10:00:00Z", created_at: "2026-01-01T10:00:00Z" }, now)).toBe("No job has used it since 4 May.");
    expect(unusedWords({ last_used_at: null, created_at: "2026-06-02T10:00:00Z" }, now)).toBe("No job has used it since it was written on 2 June.");
  });

  it("is named by whose it is", () => {
    expect(["", "Mara", "Tom"].map((by) => keptWords(by, "Mara"))).toEqual(["what everybody’s jobs go by", "your preferences", "Tom’s preferences"]);
  });
});

const trialOf = (id: string) => kept.find((each) => each.id === id)!.trial!;

describe("a trial", () => {
  it("says what it showed, and that it could not show it", () => {
    expect([trialOf("ke_copy"), trialOf("ke_offer"), trialOf("ke_dates"), { ...trialOf("ke_offer"), planned: 0 }, { ...trialOf("ke_offer"), status: "failed" }].map(conclusionWords)).toEqual([
      "It did better in a trial",
      "The trial could not show a difference",
      "It is being tried",
      "It was not tried",
      "The trial stopped",
    ]);
  });

  it("says how far it is", () => {
    expect(progressWords(trialOf("ke_dates"))).toBe("5 of 12 small tasks are done, each with and without it.");
    expect(progressWords(newTrial("ke_offer", STORY_NOW))).toBe("None of its 12 small tasks is done yet.");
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
    expect(workRows(report.verified_completion, nameOf).map(({ name, within }) => [name, within])).toEqual([
      ["All work", false],
      ["Heron Large", false],
      ["Document", true],
      ["Workbook", true],
    ]);
  });

  it("leaves out what has too few results", () => {
    render(<Intervals rows={workRows(report.verified_completion, nameOf)} />);
    expect(screen.getByRole("row", { name: /All work/ }).textContent).toBe("All work58 of 7171% to 89%");
    expect(screen.queryByRole("row", { name: /Slides/ })).toBeNull();
  });
});
