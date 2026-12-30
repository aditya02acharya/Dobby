import { check, clause, deliverable, job, limits, source, spend, strand, version, content, claim, passage } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// Jobs under way: one in its checks with a long brief, one that is learning nothing new, one paused
// and one still in the queue.

const rules = [
  "Keep every rule of the 2024 handbook. Change only how it is said.",
  "Reading age of 11 or below.",
  "Use “you” for the driver and “we” for the company.",
  "One rule to a sentence.",
  "Say what to do before saying what not to do.",
  "Keep the section numbers, because rosters refer to them.",
  "Keep the wording of the drug and alcohol policy exactly.",
  "Keep the wording of the working time rules exactly.",
  "Explain each abbreviation the first time it is used.",
  "No Latin, no “shall”.",
  "Times on a 24-hour clock.",
  "Phone numbers in one table at the back.",
  "Every table has a heading that makes sense on its own.",
  "Pictures of dashboard lights keep their labels.",
  "Mark every rule that a driver can be disciplined for.",
  "Say who to ask at the end of each section.",
  "No more than 48 pages of A5.",
  "Body text at 11 point or larger.",
  "Headings that work as a contents list.",
  "Works in black and white.",
  "Welsh place names keep their accents, such as Tŷ-draw and Pontŵr.",
  "A list of what changed in meaning, which should be empty.",
];

const doneRules = 13;

export const handbook: JobFixture = {
  detail: job({
    id: "job_handbook",
    title: "Driver handbook in plain English",
    request: rules.join("\n"),
    status: "running",
    phase: "check",
    activity: "Checking that no rule changed meaning, page 31 of 48.",
    created_at: at("07:45"),
    spend: spend("3.15", "0.36", "9.00", { by_purpose: { triage: "0.02", work: "2.20", review: "0.93" } }),
    limits: limits({ budget_usd: "9.00", deadline_at: "2027-01-08T17:00:00Z", working_minutes: 360, source_mode: "supplied_only" }, [
      { field: "source_mode", layer: "brief", clause_id: "cl_1" },
    ]),
    brief: {
      version: 2,
      purpose: "So that drivers can find and follow the rules.",
      audience: "About 300 drivers, some of whom read English as a second language",
      success: "A driver can answer ten common questions from it in under a minute each.",
      clauses: [
        ...rules.map((text, index) => clause(index + 1, text, { deliverable_ids: ["del_handbook"] })),
        clause(rules.length + 1, "Drivers get it printed, not only as a file.", { origin: "assumed", required: false }),
      ],
    },
    checks: rules.map((_, index) =>
      check(`rule_${index + 1}`, index + 1, "Holds on every page", index < doneRules ? "passed" : index === doneRules ? "running" : index === 18 ? "stale" : "not_run", {
        method: index % 3 === 0 ? "review" : "code",
        deliverable_id: "del_handbook",
        version: 3,
      }),
    ),
    deliverables: [deliverable("del_handbook", "document", "Handbook", "driver-handbook.md", [version(3, "10:02", { page_count: 48 })])],
    sources: [source(1, "Driver handbook 2024", { kind: "file", private: true, size_chars: 142_000 })],
    claims: [claim(1, "You must not drive for more than 5 hours 30 minutes without a break", [passage(1, "no more than 5.5 hours’ driving without a break", { locator: "Section 4.2" })])],
    strands: [strand("st_lead", "Handbook", { steps: 88, spent_usd: "2.22", activity: "Checking page 31 of 48" })],
    time: { working_seconds: 7_500, waiting_seconds: 0, working_limit_seconds: 21_600, deadline_at: "2027-01-08T17:00:00Z", unlikely_to_fit: null },
    if_stopped_now: {
      status: "partial",
      headline: "Written in full, and checked as far as page 31.",
      summary: "",
      gaps: [{ text: "Nine requirements are not checked on every page.", clause_id: null, check_id: null, resolution: "Closes when the checks reach page 48." }],
      disclosures: [],
      shown: [],
      not_tried: [],
      decided_at: at("10:38"),
    },
    lane: [{ state: "working", start: at("07:45"), end: null }],
  }),
  contents: [
    content(
      "del_handbook",
      3,
      "# Driver handbook\n\n## 4.2 Breaks\n\nYou must not drive for more than 5 hours 30 minutes without a break[^c1]. Take at least 30 minutes away from the wheel.\n\nIf you are stuck in traffic and will go over, call control before you do.\n\n## 4.3 Swapping shifts\n\nYou can swap a shift with another driver. Both of you must ask control first, at least 24 hours before the shift starts.\n",
    ),
  ],
};

export const survey: JobFixture = {
  detail: job({
    id: "job_survey",
    title: "Find the 2019 drainage survey",
    request: "Find the 2019 drainage survey of the Ferrow Lane yard.",
    status: "running",
    activity: "The council archive refuses the search. Dobby is trying the planning register instead, and stops at 12 steps.",
    created_at: at("10:02"),
    spend: spend("0.42", "0.10", "2.00"),
    limits: limits({ budget_usd: "2.00", working_minutes: 60 }),
    brief: {
      version: 1,
      purpose: "To know where the drains are before digging.",
      audience: "You",
      success: "The survey itself, or proof of where it is kept.",
      clauses: [clause(1, "Find the 2019 drainage survey of the Ferrow Lane yard."), clause(2, "It was made for the council.", { origin: "assumed" })],
    },
    checks: [
      check("archive", 1, "The council archive has been searched", "could_not_run", { summary: "The archive answers every search with “access refused”. This is not the same as finding nothing." }),
      check("found", 2, "The document found is the 2019 survey", "not_run"),
    ],
    strands: [strand("st_lead", "Search", { steps: 23, spent_usd: "0.42", activity: "Searching the planning register" })],
    stall: {
      since: at("10:21"),
      steps: 9,
      obstacle: "The council archive refuses the search.",
      response: "Trying the planning register instead. Dobby stops after 12 steps without anything new.",
    },
    time: { working_seconds: 1_560, waiting_seconds: 0, working_limit_seconds: 3_600, deadline_at: null, unlikely_to_fit: null },
    lane: [
      { state: "working", start: at("10:02"), end: at("10:21") },
      { state: "nothing_new", start: at("10:21"), end: null },
    ],
  }),
  contents: [],
};

export const paused: JobFixture = {
  detail: job({
    id: "job_tyres",
    title: "Tyre suppliers compared",
    request: "Compare the four tyre tenders.\nUse only the attached files.",
    status: "paused",
    activity: "Paused by you. Three of four tenders are read.",
    created_at: at("09:10"),
    spend: spend("1.10", "0", "3.00"),
    brief: {
      version: 1,
      purpose: "For Thursday’s procurement meeting.",
      audience: "Procurement",
      success: "One page with price per tyre and days to deliver.",
      clauses: [clause(1, "Compare the four tyre tenders."), clause(2, "Use only the attached files.")],
    },
    checks: [check("tenders", 1, "All four tenders are compared", "not_run"), check("files", 2, "Every source is an attached file", "passed")],
    lane: [
      { state: "working", start: at("09:10"), end: at("09:36") },
      { state: "paused", start: at("09:36"), end: null },
    ],
  }),
  contents: [],
};

export const queued: JobFixture = {
  detail: job({
    id: "job_queued",
    title: "Summarise the union’s letter",
    request: "Summarise the union’s letter of 28 December in ten lines.",
    status: "queued",
    phase: "triage",
    activity: "Three jobs are running, which is the most at one time.",
    created_at: at("10:39"),
    spend: spend("0", "0", "12.00", { calls: 0 }),
    time: { working_seconds: 0, waiting_seconds: 0, working_limit_seconds: 10_800, deadline_at: null, unlikely_to_fit: null },
  }),
  contents: [],
};
