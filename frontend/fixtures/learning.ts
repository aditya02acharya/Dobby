import type { Kept, KeptVersion, LearningReport, PromptVersion, Rate, Trial } from "../src/api/contract.ts";
import { WRITER } from "./build.ts";
import { at } from "./clock.ts";

/** Mara reads this list, and she is an owner. */
const sentence = (id: string, text: string, more: Partial<Kept> = {}): Kept => ({
  id,
  text,
  about: "result",
  kinds: [],
  yours: true,
  everybody: false,
  offered: false,
  by: "Mara Lindqvist",
  version: 1,
  suggested: false,
  job_id: null,
  job_title: "",
  evidence: "",
  trial: null,
  last_used_at: at("2026-12-22 10:00"),
  created_at: at("2026-11-10 10:00"),
  ...more,
});

/** As the server words a trial that has ended. */
function tried(subject: string, better: number, worse: number, more: Partial<Trial>): Trial {
  const cases = 12;
  return {
    id: `tr_${subject}`,
    subject,
    status: "done",
    planned: cases,
    cases,
    better,
    worse,
    same: cases - better - worse,
    baseline_cost_usd: "1.94",
    candidate_cost_usd: "2.05",
    conclusion: "insufficient evidence",
    explanation: `Of ${cases} tasks, ${better} went better and ${worse} went worse.`,
    model: WRITER,
    at: at("2026-12-14 03:10"),
    ...more,
  };
}

/** A trial that has just been asked for. */
export const newTrial = (subject: string, now: string): Trial =>
  tried(subject, 0, 0, { status: "running", cases: 0, same: 0, baseline_cost_usd: "0", candidate_cost_usd: "0", conclusion: "", explanation: "", at: now });

export const kept: Kept[] = [
  sentence("ke_dates", "Write out the year in every date of a table that spans a new year.", {
    yours: false,
    by: "Tom Braddock",
    offered: true,
    kinds: ["document", "spreadsheet"],
    trial: tried("ke_dates", 2, 0, { status: "running", cases: 5, same: 3, baseline_cost_usd: "0", candidate_cost_usd: "0", conclusion: "", explanation: "", at: at("10:31") }),
    created_at: at("2026-12-29 16:20"),
  }),
  sentence("ke_offer", "When two letters from one sender disagree, look for the one that says it replaces the other.", {
    yours: false,
    by: "Tom Braddock",
    offered: true,
    about: "method",
    trial: tried("ke_offer", 1, 0, { explanation: "Of 12 tasks, 1 went better and 0 went worse. That could easily be chance.", at: at("2026-12-29 03:10") }),
    created_at: at("2026-12-28 18:00"),
  }),
  sentence("ke_board", "Board papers put the decision first.", { kinds: ["document", "slides"], version: 2 }),
  sentence("ke_money", "Write money as £2.79m, not £2,790,000.", {
    suggested: true,
    job_id: "job_depot",
    job_title: "Depot charging options",
    evidence: "Please always write millions with an m.",
  }),
  sentence("ke_winter", "Give times of services in the winter timetable.", { last_used_at: null, created_at: at("2026-06-02 10:00") }),
  sentence("ke_copy", "Change every input of a workbook in a copy before calling it done.", { yours: false, everybody: true, about: "method", kinds: ["spreadsheet"], version: 3, trial: tried("ke_copy", 7, 0, { conclusion: "better" }) }),
  sentence("ke_units", "State the unit in the head of a column, not in its cells.", { yours: false, everybody: true, by: "Tom Braddock" }),
];

const version = (number: number, text: string, more: Partial<KeptVersion> = {}): KeptVersion => ({
  version: number,
  text,
  about: "result",
  kinds: [],
  author: "Mara Lindqvist",
  created_at: at("2026-11-10 10:00"),
  ...more,
});

/** Newest first. A sentence that is not here has never been changed. */
export const keptVersions: Record<string, KeptVersion[]> = {
  ke_board: [
    version(2, "Board papers put the decision first.", { kinds: ["document", "slides"] }),
    version(1, "Put the decision first.", { created_at: at("2026-11-02 10:00") }),
  ],
  ke_copy: [
    version(3, "Change every input of a workbook in a copy before calling it done.", { about: "method", kinds: ["spreadsheet"], created_at: at("2026-12-15 08:30") }),
    version(2, "Change the inputs of a workbook in a copy before calling it done.", { about: "method", kinds: ["spreadsheet"], created_at: at("2026-12-13 17:00") }),
    version(1, "Change the inputs of a workbook before calling it done.", { about: "method", created_at: at("2026-12-12 15:00") }),
  ],
};

/** What the server says in fields besides the label. */
function aboutLabel(label: string): Pick<Rate, "model" | "deliverable_kind" | "version" | "on"> {
  const [first = "", second = ""] = label.split(", ");
  const nothing = { model: "", deliverable_kind: "", version: "", on: "" };
  if (first.startsWith("learn@")) return { ...nothing, version: first, on: second };
  return label === "All work" ? nothing : { ...nothing, model: first, deliverable_kind: second };
}

const rate = (label: string, successes: number, total: number, interval?: readonly [number, number]): Rate => ({
  label,
  ...aboutLabel(label),
  successes,
  total,
  low: interval?.[0] ?? null,
  high: interval?.[1] ?? null,
  enough: interval !== undefined,
});

export const report: LearningReport = {
  checked_jobs: 71,
  verified_completion: [
    rate("All work", 58, 71, [0.712, 0.89]),
    rate("gw_house/heron-large", 49, 57, [0.747, 0.927]),
    rate("gw_house/heron-large, answer", 3, 3),
    rate("gw_house/heron-large, document", 27, 29, [0.78, 0.981]),
    rate("gw_house/heron-large, spreadsheet", 15, 22, [0.473, 0.836]),
    rate("gw_house/heron-large, slides", 4, 5),
    rate("gw_house/wren-mini", 9, 14),
    rate("gw_house/wren-mini, answer", 9, 14),
  ],
  confident_errors: 4,
  needless_refusals: 2,
  cost_per_verified_usd: "2.31",
  median_minutes: 38,
  interruptions_per_job: 1.2,
  approval_rate: 0.86,
  improver: [
    rate("learn@1, suggestions from real jobs", 2, 9),
    rate("learn@1, same problems for every version", 6, 24, [0.12, 0.449]),
    rate("learn@2, same problems for every version", 13, 24, [0.351, 0.721]),
  ],
  notes: [
    "Of 62 jobs called complete and then judged, 58 were right.",
    "The cost of 3 model calls is not known, so real costs are higher.",
  ],
};

/** What the server says before anybody has judged a job. */
export const emptyReport: LearningReport = {
  checked_jobs: 0,
  verified_completion: [],
  confident_errors: 0,
  needless_refusals: 0,
  cost_per_verified_usd: null,
  median_minutes: null,
  interruptions_per_job: null,
  approval_rate: null,
  improver: [],
  notes: [
    "Too little evidence to judge: 0 of 0 finished jobs have a verdict from a person, and rates need at least 20. Mark results as right or wrong to add to it.",
  ],
};

function shipped(name: string, note: string, text: string, more: Partial<PromptVersion> = {}): PromptVersion {
  return {
    name,
    version: "1",
    active: true,
    origin: "shipped",
    text,
    score: null,
    baseline_score: null,
    cases: 0,
    note,
    model: "",
    created_at: at("10:40"),
    ...more,
  };
}

const LEAD = `You carry out one job for one person, from the brief to finished deliverables.

The brief is the agreement. "Stated" lines come from the person. "Assumed" lines are guesses.

Evidence
- Every statement about the world that matters to the reader needs a source you opened.
- Give a calculation with its inputs.`;

const TRIAGE = `You record what a request asks for, before any work starts.

What you miss is not checked. What you invent costs the person time and money.`;

export const prompts: PromptVersion[] = [
  shipped("lead", "Carry out a substantial job from its brief to checked deliverables.", LEAD, { active: false }),
  shipped("lead", "Compared with 1 on gw_house/heron-large. The scores are held-out.", LEAD.replace("- Give a calculation with its inputs.", "- Give a calculation with its inputs, and do it once more with other numbers.\n- Before you start on a clause, name what would prove it."), {
    version: "1.a41f",
    origin: "optimised",
    score: 0.81,
    baseline_score: 0.74,
    cases: 60,
    created_at: at("2026-12-20 02:00"),
  }),
  shipped("lead", "Fewer words, for a small model.", LEAD.replace("The brief is the agreement. ", ""), {
    version: "tom-2",
    origin: "person",
    model: "gw_house/harrier-9b",
    created_at: at("2026-12-22 14:00"),
  }),
  shipped("lead.guided", "The same job as `lead`, with a fixed routine for models that need one.", "You carry out one job for one person.\n\nIn every step, call one tool, read its result, then decide the next step."),
  shipped("triage", "Record what a new request asks for, before any work starts.", TRIAGE),
  shipped("triage", "Compared with 1 on gw_house/wren-mini. The scores are held-out.", `${TRIAGE}\n\nName the reader of every deliverable.`, {
    version: "1.0c7e",
    active: false,
    origin: "optimised",
    score: 0.7,
    baseline_score: 0.72,
    cases: 41,
    created_at: at("2026-12-18 02:00"),
  }),
  shipped("support_review", "Judge whether one cited passage supports one claim.", "Decide whether a passage supports a claim. Use only what you are shown."),
  shipped("sceptic", "Look in one inspected source for anything that speaks against the claims.", "You look for reasons why claims in a report could be wrong or incomplete."),
  shipped("learn", "Suggest one sentence to keep for later jobs, from what happened in a finished one.", "You read what went wrong or was corrected in a finished job, and say whether one sentence is worth keeping for later jobs."),
  shipped("tool.cite", "Describes the tool that records a claim.", "Record one statement and what it rests on."),
  shipped("tool.search_web", "Describes the tool that searches the web.", "Search the web. Results show what to open, and are not evidence."),
];

/** What the optimiser tried, the latest first. The words of a rejected wording are not kept. */
export const promptTrials: Trial[] = [
  tried("prompt:lead@1.c07d", 3, 8, {
    id: "tr_lead_c07d",
    planned: 0,
    cases: 60,
    same: 49,
    conclusion: "worse",
    explanation: "It did worse on the held-out cases. It lost a case about instructions hidden in a source.",
    at: at("2026-12-27 02:00"),
  }),
  tried("prompt:lead@1.a41f", 9, 2, { id: "tr_lead_a41f", planned: 0, cases: 60, same: 49, conclusion: "better", explanation: "It passed the gate.", at: at("2026-12-20 02:00") }),
];
