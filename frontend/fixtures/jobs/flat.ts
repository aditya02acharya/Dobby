import type { Choice, ChoiceCriterion, ChoiceOption, ChoiceValue } from "../../src/api/contract.ts";
import type { JobFixture } from "../build.ts";
import { check, claim, clause, content, deliverable, job, material, nothingToDigest, passage, quoted, receipt, source, spend, version } from "../build.ts";
import { at } from "../clock.ts";

// Somebody has to choose, and the text recommends what comes first. What the server works out when
// the way to work no longer counts stands in `weighed`: another flat, which the text does not name.

const PAPER = "del_flats";

const statements = [
  "Elm Street 4 costs 980 € a month.",
  "From Elm Street 4 the way to work takes 35 minutes.",
  "Elm Street 4 has no balcony.",
  "Harbour Row 12 costs 1,160 € a month.",
  "From Harbour Row 12 the way to work takes 20 to 25 minutes.",
  "At Harbour Row 12, 38 dB were measured at night.",
  "Harbour Row 12 has a balcony.",
  "Mill Lane 7 costs 1,420 € a month.",
  "From Mill Lane 7 the way to work takes 10 minutes.",
  "Mill Lane 7 has a balcony.",
  "Station Road 31 costs 1,090 € a month.",
  "From Station Road 31 the way to work takes 40 minutes.",
  "At Station Road 31, 55 dB were measured at night.",
  "Station Road 31 has no balcony.",
];

const value = (text: string, from: number | null, reason = ""): ChoiceValue => ({ text, claim: from, reason, at: [] });
const option = (name: string, values: ChoiceValue[], more: Partial<ChoiceOption> = {}): ChoiceOption => ({ name, values, out: "", beaten_by: "", ...more });
const criterion = (name: string, importance: ChoiceCriterion["importance"], said = "", limit = ""): ChoiceCriterion => ({ name, importance, said, limit, set_by: "", limit_at: null, less_is_better: null });

const harbour = option("Harbour Row 12", [value("1,160 €", 4), value("20 to 25 minutes", 5), value("38 dB", 6), value("Yes", 7)]);
const elm = option("Elm Street 4", [
  value("980 €", 1),
  value("35 minutes", 2),
  value("38 dB", null, "It is a side street, like the one at the harbour that was measured."),
  value("No", 3),
]);
const rest = [
  option("Station Road 31", [value("1,090 €", 11), value("40 minutes", 12), value("55 dB", 13), value("No", 14)], { beaten_by: "Elm Street 4" }),
  option("Mill Lane 7", [value("1,420 €", 8), value("10 minutes", 9), value("", null), value("Yes", 10)], { out: "1,420 € is over your limit of 1,300 €" }),
];

/** As the server places them. Yes and no have no place. */
const ENDS: Record<string, [number, number]> = { rent: [980, 1420], "way to work": [10, 40], "noise at night": [38, 55] };
function scale(name: string, text: string): number[] {
  const ends = ENDS[name];
  return ends ? (text.replace(",", "").match(/\d+/g) ?? []).map((each) => (Number(each) - ends[0]) / (ends[1] - ends[0])) : [];
}
function placed(from: Choice): Choice {
  return {
    ...from,
    criteria: from.criteria.map((each) => ({ ...each, limit_at: scale(each.name, each.limit)[0] ?? null, less_is_better: each.name in ENDS ? true : null })),
    options: from.options.map((one) => ({ ...one, values: one.values.map((each, index) => ({ ...each, at: scale(from.criteria[index]!.name, each.text) })) })),
  };
}

const choice: Choice = placed({
  id: "cho_flat",
  number: 1,
  question: "Which of the four flats should we take?",
  of_people: false,
  criteria: [
    criterion("rent", "most", "The rent matters most to us", "at most 1,300 €"),
    criterion("way to work", "much", "then the way to work"),
    criterion("noise at night", "some"),
    criterion("balcony", "little"),
  ],
  options: [harbour, elm, ...rest],
  winner: "Harbour Row 12",
  close: false,
  result: "Harbour Row 12 comes first.",
  because:
    "It is ahead of Elm Street 4 on way to work (20 to 25 minutes against 35 minutes). Here that weighs more with the rest than rent (980 € against 1,160 €), where Elm Street 4 is ahead.",
  would_change: "If the rent of Harbour Row 12 rose above your limit of 1,300 €, it would be out.",
  instead: "",
  text_says: "",
  question_id: null,
  changed_at: at("2026-12-28 10:21"),
});

const paper = `# Which flat

We recommend Harbour Row 12.[^c15] The way to work is ten minutes shorter than from Elm Street 4,[^c2] and it has a balcony.[^c7]

Mill Lane 7 costs 1,420 € a month,[^c8] which is more than you want to pay.
`;

export const flat: JobFixture = {
  detail: job({
    id: "job_flat",
    title: "Which flat to take",
    request: "Which of the four flats should we take? The rent matters most to us, then the way to work. We can pay at most 1,300 € a month.",
    status: "complete",
    created_at: at("2026-12-28 09:40"),
    finished_at: at("2026-12-28 10:24"),
    spend: spend("0.31", "0", "12.00"),
    outcome: {
      status: "complete",
      headline: "Harbour Row 12 is the flat to take.",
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
      decided_at: at("2026-12-28 10:24"),
    },
    brief: {
      version: 1,
      purpose: "Decide which flat to take.",
      audience: "You",
      success: "One flat is recommended.",
      clauses: [clause(1, "One of the four flats is recommended."), clause(2, "No flat costs more than 1,300 € a month.")],
    },
    materials: [material("A", "flats.csv", { receipt: receipt("4 rows, 5 columns", { unit: "row", total: 4 }) })],
    checks: [1, 2].map((line) =>
      check(`flat${line}`, line, `Requirement ${line}`, "passed", {
        method: "review",
        deliverable_id: PAPER,
        version: 1,
        proofs: [quoted("We recommend Harbour Row 12.", PAPER, 1)],
      }),
    ),
    deliverables: [deliverable(PAPER, "document", "Which flat", "which-flat.md", [version(1, "2026-12-28 10:22", { page_count: 1 })])],
    sources: [source(1, "flats.csv", { kind: "file", private: true })],
    claims: [
      ...statements.map((text, at_) => claim(at_ + 1, text, [passage(1, text)])),
      claim(15, "“Which of the four flats should we take?”: the options, weighed by what counts for the choice", [], {
        kind: "interpretation",
        working: "Each value as a share of the larger one, times how much it counts.",
        inputs: statements.map((_, at_) => at_ + 1),
      }),
    ],
    choices: [choice],
  }),
  contents: [content(PAPER, 1, paper)],
  weighed: {
    "way to work none": {
      ...choice,
      options: placed({ ...choice, options: [elm, harbour, ...rest] }).options,
      winner: "Elm Street 4",
      close: true,
      result: "Elm Street 4 comes first, but it is close.",
      because: "It is ahead of Harbour Row 12 on rent (980 € against 1,160 €). Here that weighs more than balcony, where Harbour Row 12 is ahead.",
      would_change: "If balcony counted some, Harbour Row 12 would come first.",
      text_says: "The text recommends Harbour Row 12, and Elm Street 4 comes first here.",
    },
  },
};
