import type { Outcome } from "../../src/api/contract.ts";
import { check, claim, clause, command, content, deliverable, job, jobRound, material, nothingToDigest, passage, receipt, source, spend, strand, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// A job that was finished twice and is in its third round, with everything that rounds leave behind.

const report = `# Electric buses by depot

Harrow Lane has 41 electric buses in service[^c1]. Elm Street has 63[^c2].

## Chargers

Harrow Lane has 24 chargers[^c3].
`;

const done = (headline: string, decided: string): Outcome => ({
  status: "complete",
  headline,
  summary: "",
  gaps: [],
  disclosures: [],
  said: "",
  shown: [],
  not_tried: [],
  usual: [],
  ended_by: "handed_in",
  digest: nothingToDigest,
  guesses: [],
  sent: [],
  decided_at: at(decided),
});

const REQUEST = "How many electric buses does each depot have?\nIn English, at most 2 pages.";

export const chargers: JobFixture = {
  detail: job({
    id: "job_chargers",
    title: "Electric buses and chargers by depot",
    request: REQUEST,
    status: "running",
    activity: "Two assistants are reading: Birch and Cedar.",
    created_at: at("2026-12-28 09:10"),
    round: 3,
    said_share: 0.04,
    spend: spend("2.35", "0.08", "5.00", { round_usd: "0.40" }),
    time: {
      working_seconds: 4_020,
      waiting_seconds: 0,
      working_limit_seconds: 7_200,
      deadline_at: null,
      unlikely_to_fit: null,
      round_working_seconds: 540,
    },
    brief: {
      version: 4,
      purpose: "To plan where the next buses go.",
      audience: "The fleet office",
      success: "Each depot has its buses and its chargers.",
      clauses: [
        clause(1, "The number of electric buses at each depot."),
        clause(2, "The report is in English and has at most 2 pages.", {
          words: "In English, at most 2 pages.",
          changed_by: [{ command_id: "cmd_french", words: "Write it in French.", suggestion: "The report is in French and has at most 2 pages." }],
        }),
        clause(3, "A table lists the depots with their chargers.", {
          origin: "assumed",
          words: "Also list the depots with their chargers.",
          command_id: "cmd_chargers",
          round: 2,
        }),
      ],
    },
    materials: [
      material("A", "chargers.csv", {
        size_bytes: 2_140,
        receipt: receipt("38 rows", { unit: "row", total: 38 }),
        added_at: at("2026-12-29 14:02"),
        command_id: "cmd_chargers",
      }),
    ],
    commands: [
      command("cmd_chargers", "Also list the depots with their chargers.", {
        kind: "revise",
        round: 2,
        standing: "covered",
        lines: [3],
        materials: ["A"],
        at: at("2026-12-29 14:02"),
        applied_at: at("2026-12-29 14:02"),
        applied_at_step: 14,
        read_by: [{ strand_id: "st_lead", name: "Lead", step: 15 }],
      }),
      command("cmd_cost", "Add what each charger cost.", {
        number: 2,
        round: 2,
        standing: "withdrawn",
        status: "withdrawn",
        at: at("2026-12-29 14:10"),
        applied_at: at("2026-12-29 14:11"),
        applied_at_step: 17,
      }),
      command("cmd_french", "Write it in French.", {
        number: 3,
        kind: "revise",
        round: 3,
        lines: [2],
        at: at("10:28"),
        applied_at: at("10:28"),
        applied_at_step: 22,
        read_by: [{ strand_id: "st_lead", name: "Lead", step: 23 }],
      }),
      command("cmd_birch", "Birch Town, not Birch Hill.", {
        number: 4,
        round: 3,
        strand_id: "st_birch",
        at: at("10:35"),
        applied_at: at("10:35"),
        applied_at_step: 25,
        read_by: [{ strand_id: "st_birch", name: "Birch", step: 6 }],
      }),
    ],
    rounds: [
      jobRound(1, "2026-12-28 09:10", {
        closed_at: at("2026-12-28 09:46"),
        text: REQUEST,
        lines: [1, 2],
        files: [{ deliverable_id: "del_chargers", before: null, after: 1, changed: 0, of: 0, first: [] }],
        outcome: done("Two depots have 104 electric buses.", "2026-12-28 09:46"),
        spent_usd: "1.20",
        working_seconds: 2_160,
      }),
      jobRound(2, "2026-12-29 14:02", {
        closed_at: at("2026-12-29 14:24"),
        command_id: "cmd_chargers",
        text: "Also list the depots with their chargers.",
        instructions: ["cmd_cost"],
        lines: [3],
        files: [{ deliverable_id: "del_chargers", before: 1, after: 2, changed: 2, of: 4, first: ["Chargers", "Harrow Lane has 24 chargers."] }],
        materials: ["A"],
        outcome: done("Harrow Lane has 24 chargers for its 41 buses.", "2026-12-29 14:24"),
        spent_usd: "0.75",
        working_seconds: 1_320,
      }),
      jobRound(3, "10:28", {
        status: "open",
        command_id: "cmd_french",
        text: "Write it in French.",
        instructions: ["cmd_birch"],
        lines: [2],
        spent_usd: "0.40",
        working_seconds: 540,
      }),
    ],
    checks: [
      check("buses", 1, "Each depot has its number", "passed", { method: "review" }),
      check("length", 2, "In English, at most 2 pages", "stale", { method: "review" }),
      check("chargers", 3, "The depots are listed with their chargers", "passed", { method: "review" }),
    ],
    deliverables: [
      deliverable("del_chargers", "document", "Report", "buses-by-depot.md", [version(1, "2026-12-28 09:40"), version(2, "2026-12-29 14:19")]),
    ],
    sources: [
      source(1, "Fleet register, December 2026", { retrieved_at: at("2026-12-28 09:15") }),
      source(2, "chargers.csv", { kind: "file", private: true, retrieved_at: at("2026-12-29 14:04") }),
    ],
    claims: [
      claim(1, "Harrow Lane has 41 electric buses in service", [passage(1, "Harrow Lane: 41 electric")]),
      claim(2, "Elm Street has 63", [passage(1, "Elm Street: 63 electric")]),
      claim(3, "Harrow Lane has 24 chargers", [passage(2, "Harrow Lane,24", { locator: "Row 7" })]),
    ],
    strands: [
      strand("st_lead", "Electric buses and chargers by depot", { steps: 26, spent_usd: "2.21" }),
      strand("st_birch", "Birch", {
        role: "assistant",
        assignment: "What do people in Birch Town call the depot and its chargers in French?",
        steps: 6,
        spent_usd: "0.08",
        activity: "Reading the page of the Birch Town depot",
        round: 3,
        lines: [2, 3],
        sources: ["1"],
        facts: ["c3"],
        claims: [],
      }),
      strand("st_cedar", "Cedar", {
        role: "assistant",
        assignment: "Which French words does the fleet office use for its buses?",
        steps: 4,
        spent_usd: "0.06",
        activity: "Looking for the French fleet register",
        round: 3,
        lines: [2],
      }),
    ],
  }),
  contents: [content("del_chargers", 1, report.split("\n## ")[0] ?? ""), content("del_chargers", 2, report)],
};

const ROUNDS = 41;

const tariffs = `# What each season ticket costs

A season ticket for one zone costs $48 a month[^c1]. A second zone adds $14[^c2].

Children travel free with an adult.
`;

/** The day a round of the long job was asked for: one every third day since August. */
const roundDay = (number: number) => new Date(Date.parse("2026-08-20T09:00:00Z") + number * 3 * 86_400_000).toISOString().slice(0, 10);

const wishes = [
  "Say what a second zone costs, in the first paragraph and not in a table. The people at the counter read this aloud, and a table cannot be read aloud. Leave the third zone out until the council has decided on it in the spring.",
  "Never write “from $48”. Write the price.",
  "Shorter.",
  "Take the student ticket out again. It ends in June.",
];

/** A job that has gone on for 41 rounds. What was said takes more room than the work can spare. */
export const seasonTickets: JobFixture = {
  detail: job({
    id: "job_tickets",
    title: "What each season ticket costs",
    request: "What does each season ticket cost?",
    status: "complete",
    created_at: at("2026-08-20 09:00"),
    finished_at: at(`${roundDay(ROUNDS)} 09:20`),
    headline: "A season ticket for one zone costs $48 a month, and a second zone adds $14.",
    round: ROUNDS,
    said_share: 0.46,
    spend: spend("21.30", "0", "5.00", { round_usd: "0.52" }),
    time: { working_seconds: 49_200, waiting_seconds: 0, working_limit_seconds: 7_200, deadline_at: null, unlikely_to_fit: null, round_working_seconds: 1_200 },
    outcome: done("A season ticket for one zone costs $48 a month, and a second zone adds $14.", `${roundDay(ROUNDS)} 09:20`),
    brief: {
      version: ROUNDS,
      purpose: "",
      audience: "The counter",
      success: "",
      clauses: [
        clause(1, "The price of each season ticket."),
        clause(2, "The student ticket is listed.", {
          changed_by: [{ command_id: "cmd_t5", words: wishes[3]!, suggestion: "The student ticket is not listed." }],
        }),
      ],
    },
    commands: Array.from({ length: ROUNDS - 1 }, (_, index) =>
      command(`cmd_t${index + 2}`, wishes[index % wishes.length]!, {
        number: index + 1,
        kind: "revise",
        round: index + 2,
        lines: index === 3 ? [2] : [],
        at: at(`${roundDay(index + 2)} 09:00`),
        applied_at: at(`${roundDay(index + 2)} 09:00`),
      }),
    ),
    rounds: Array.from({ length: ROUNDS }, (_, index) =>
      jobRound(index + 1, `${roundDay(index + 1)} 09:00`, {
        closed_at: at(`${roundDay(index + 1)} 09:20`),
        command_id: index === 0 ? null : `cmd_t${index + 1}`,
        text: index === 0 ? "What does each season ticket cost?" : wishes[(index - 1) % wishes.length]!,
        files: [{ deliverable_id: "del_tickets", before: null, after: 1, changed: 0, of: 0, first: [] }],
        outcome: done("A season ticket for one zone costs $48 a month.", `${roundDay(index + 1)} 09:20`),
        spent_usd: "0.52",
        working_seconds: 1_200,
      }),
    ),
    checks: [check("prices", 1, "Each ticket has its price", "passed", { method: "review" }), check("student", 2, "The student ticket is listed", "stale", { method: "review" })],
    deliverables: [
      deliverable("del_tickets", "document", "Prices", "season-tickets.md", [version(1, "2026-08-23 09:18")], {
        locked: [{ id: "lock_children", text: "Children travel free with an adult.", reason: "", removed: false }],
      }),
    ],
    sources: [source(1, "Season tickets, Calder Valley Buses", { retrieved_at: at("2026-08-23 09:05") })],
    claims: [
      claim(1, "A season ticket for one zone costs $48 a month", [passage(1, "One zone: $48 a month")]),
      claim(2, "A second zone adds $14", [passage(1, "Each further zone: $14")]),
    ],
  }),
  contents: [content("del_tickets", 1, tariffs)],
};
