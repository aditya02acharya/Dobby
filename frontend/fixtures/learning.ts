import type { LearningReport, Memory, MemoryVersion, PromptVersion, Rate, Trial } from "../src/api/contract.ts";
import { WRITER } from "./build.ts";
import { at } from "./clock.ts";

function memory(id: string, text: string, more: Partial<Memory>): Memory {
  return {
    id,
    kind: "preference",
    status: "active",
    text,
    applies_to: "",
    origin: "person",
    job_id: null,
    uses: 0,
    helped: 0,
    evidence: "",
    trial: null,
    expires_at: null,
    created_at: at("2026-11-10 10:00"),
    updated_at: at("2026-11-10 10:00"),
    ...more,
  };
}

const method = (id: string, text: string, more: Partial<Memory>): Memory => memory(id, text, { kind: "method", origin: "job", ...more });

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

export const memories: Memory[] = [
  memory("me_board", "Board papers put the decision first.", { applies_to: "board paper, slides", uses: 6, helped: 5 }),
  memory("me_money", "Write money as £2.79m, not £2,790,000.", { uses: 9, helped: 8 }),
  memory("me_winter", "Give times of services in the winter timetable.", { applies_to: "timetable, rota", uses: 1, helped: 1, expires_at: at("2027-03-28 00:00") }),
  memory("me_pence", "Round every sum to whole pounds.", { status: "retired", uses: 2, helped: 0 }),
  memory("me_title", "I am Head of Fleet at Calder Valley Transport.", { kind: "personal", uses: 4, helped: 3 }),
  memory("me_leave", "I do not work on Fridays.", { kind: "personal", applies_to: "meeting, deadline" }),
  method("me_offer", "When two letters from one sender disagree, look for the one that says it replaces the other.", {
    status: "candidate",
    job_id: "job_depot",
    applies_to: "document, letter, quote",
    evidence: "This offer replaces our letter of 2 November.",
    trial: tried("me_offer", 7, 0, { conclusion: "better", at: at("2026-12-29 03:10") }),
    created_at: at("2026-12-28 18:00"),
    updated_at: at("2026-12-28 18:00"),
  }),
  method("me_dates", "Write out the year in every date of a table that spans a new year.", {
    status: "candidate",
    job_id: "job_timetable",
    applies_to: "document, spreadsheet, timetable",
    evidence: "The person changed “4 Jan” to “4 January 2027” in eleven rows.",
    trial: tried("me_dates", 2, 0, { status: "running", cases: 5, same: 3, baseline_cost_usd: "0", candidate_cost_usd: "0", conclusion: "", explanation: "", at: at("10:31") }),
    created_at: at("2026-12-29 16:20"),
    updated_at: at("2026-12-29 16:20"),
  }),
  method("me_totals", "Recalculate every total from its rows before writing the summary.", {
    status: "candidate",
    job_id: "job_lease",
    applies_to: "spreadsheet, analysis",
    evidence: "The total in the summary was £1,200 lower than the rows it names.",
    created_at: at("2026-12-27 18:00"),
    updated_at: at("2026-12-27 18:00"),
  }),
  method("me_bullets", "Put the findings of a report in bullet points.", {
    status: "candidate",
    job_id: "job_website",
    applies_to: "document",
    evidence: "Asked for the findings as a list.",
    trial: tried("me_bullets", 1, 2, {
      explanation: "Of 12 tasks, 1 went better and 2 went worse. That could easily be chance. What went wrong with it: The reasons between the findings were lost.",
      at: at("2026-12-26 03:10"),
    }),
    created_at: at("2026-12-25 11:00"),
    updated_at: at("2026-12-25 11:00"),
  }),
  method("me_early", "Finish the summary first and fit the evidence to it.", {
    status: "candidate",
    origin: "person",
    applies_to: "document",
    trial: tried("me_early", 0, 6, {
      conclusion: "worse",
      explanation: "Of 12 tasks, 0 went better and 6 went worse. What went wrong with it: Two figures in the summary were not in the material.",
      at: at("2026-12-24 03:10"),
    }),
    created_at: at("2026-12-23 11:00"),
    updated_at: at("2026-12-23 11:00"),
  }),
  method("me_scans", "Read the scan itself when the text taken from it has gaps.", {
    status: "candidate",
    job_id: "job_slides",
    applies_to: "scan",
    evidence: "Page 3 was read as empty, and the scan shows a table.",
    trial: tried("me_scans", 1, 0, {
      status: "failed",
      cases: 4,
      same: 3,
      conclusion: "",
      explanation: "It could not be finished. House gateway stopped answering.",
      at: at("2026-12-22 03:10"),
    }),
    created_at: at("2026-12-21 11:00"),
    updated_at: at("2026-12-21 11:00"),
  }),
  method("me_copy", "Change every input of a workbook in a copy before calling it done.", {
    job_id: "job_slides",
    applies_to: "spreadsheet",
    uses: 7,
    helped: 6,
    evidence: "The saving did not change when the grid tariff did.",
    trial: tried("me_copy", 6, 0, { conclusion: "better" }),
    updated_at: at("2026-12-15 08:30"),
  }),
  method("me_units", "State the unit in the head of a column, not in its cells.", { origin: "person", applies_to: "spreadsheet, analysis", uses: 3, helped: 3 }),
  method("me_short", "Answer in one sentence.", {
    status: "retired",
    job_id: "job_website",
    applies_to: "answer",
    uses: 5,
    helped: 1,
    evidence: "Asked for a shorter answer.",
  }),
];

const version = (number: number, text: string, more: Partial<MemoryVersion> = {}): MemoryVersion => ({
  version: number,
  status: "active",
  text,
  applies_to: "",
  author: "Mara Lindqvist",
  created_at: at("2026-11-10 10:00"),
  ...more,
});

/** Newest first. A memory that is not here has never been changed. */
export const memoryVersions: Record<string, MemoryVersion[]> = {
  me_board: [
    version(2, "Board papers put the decision first.", { applies_to: "board paper, slides" }),
    version(1, "Put the decision first.", { created_at: at("2026-11-02 10:00") }),
  ],
  me_copy: [
    version(3, "Change every input of a workbook in a copy before calling it done.", { applies_to: "spreadsheet", created_at: at("2026-12-15 08:30") }),
    version(2, "Change every input of a workbook in a copy before calling it done.", { applies_to: "spreadsheet", status: "candidate", created_at: at("2026-12-13 17:00"), author: "Tom Braddock" }),
    version(1, "Change the inputs of a workbook before calling it done.", { applies_to: "workbook", status: "candidate", created_at: at("2026-12-12 15:00"), author: "Dobby" }),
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
    rate("learn@1, lessons from real jobs", 2, 9),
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
  shipped("learn", "Propose reusable lessons from a finished job. A person or a trial decides on them.", "Read the record of a finished job and propose at most two lessons.\n\nMost jobs hold none."),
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
