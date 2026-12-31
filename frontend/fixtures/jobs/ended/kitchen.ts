import type { Guess } from "../../../src/api/contract.ts";
import type { JobFixture } from "../../build.ts";
import { action, check, claim, clause, content, deliverable, job, material, nothingToDigest, passage, question, receipt, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// Everything at once: two files with wrong figures, questions only a person can settle, and an e-mail
// that the limits of the job did not allow.

const COSTS = "del_costs";
const PROPOSAL = "del_proposal";
const files = {
  A: material("A", "Meal count spring 2026.csv", {
    media_type: "text/csv",
    size_bytes: 165,
    receipt: receipt("4 rows, 4 columns", { unit: "row", total: 4 }),
    covered: { words: "All 4 rows", shown: 4, of: 4, by_program: false },
  }),
  B: material("B", "Old quote 2019.txt", {
    media_type: "text/plain",
    size_bytes: 75,
    receipt: receipt("1 line", { unit: "line", total: 1 }),
    use: "background",
    use_origin: "inferred",
    covered: { words: "All of it", shown: 1, of: 1, by_program: false },
  }),
};
const guesses: Guess[] = [
  {
    ref: "p2",
    text: "81 percent of the pupils eat lunch at school.",
    why: "It is the share of the county's schools that cook themselves. At 68 percent, as in your own count from last spring, a meal costs about 26 pence more.",
    changes: "result",
    question_id: "qu_2",
    clause_id: null,
  },
  {
    ref: "line 7",
    text: "Lunch is cooked on 190 school days a year.",
    why: "That is the usual number of school days. If holiday clubs eat as well it is nearer 230, and cooking at school becomes cheaper for each meal.",
    changes: "result",
    question_id: null,
    clause_id: "cl_7",
  },
  { ref: "B", text: "“Old quote 2019.txt” is only background.", why: "", changes: "result", question_id: null, clause_id: null },
];

export const kitchen: JobFixture = {
  detail: job({
    id: "job_kitchen",
    title: "Cook at school or have meals delivered",
    request: "Our primary school has 420 pupils and the catering contract ends in July. Work out whether we should build a kitchen and cook ourselves. I need a workbook with the costs and a short proposal for the governors. Compare cooking ourselves, a delivered hot meal and a delivered cold meal, say what a meal costs, what equipment we need and what it costs, which grants there are and which staff with how many hours. Ask the landlord about the hood.",
    status: "partial",
    created_at: at("09:00"),
    updated_at: at("09:00:09"),
    spend: spend("6.95", "0", "12.00"),
    outcome: {
      status: "partial",
      headline: "This question is still open: “May the school put an extraction hood through the roof, or does the landlord have to agree?”, and 6 more things are open.",
      summary: "Delivered: kitchen-costs.xlsx (version 1) and kitchen-proposal.md (version 1). 5 of 11 checks passed.",
      gaps: [
        {
          text: "This question is still open: “May the school put an extraction hood through the roof, or does the landlord have to agree?”",
          to_do: "Answer it.",
          finding: "This question is still open: “May the school put an extraction hood through the roof, or does the landlord have to agree?”",
          clause_id: null,
          check_id: null,
          also: [],
          resolution: "it is answered",
        },
        {
          text: "“It compares cooking at school, a delivered hot meal and a delivered cold meal.” is not met: the proposal compares cooking at school with a delivered hot meal, whereas the delivered cold meal appears only in one sentence that says no price was found; the workbook likewise has two columns and not three.",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 1, “It compares cooking at school, a delivered hot meal and a delivered cold meal.”, is not met. The proposal compares cooking at school with a delivered hot meal, whereas the delivered cold meal appears only in one sentence that says no price was found; the workbook likewise has two columns and not three. One might accept this as an openly declared gap, but the requirement asks for a comparison of three ways and only two are compared.",
          clause_id: "cl_1",
          check_id: "ck_kitchen1",
          also: [],
          resolution: "this is put right: A third column for the delivered cold meal with a price or, if none can be found, with a quote that was asked for, and a sentence on what the comparison would look like.",
        },
        {
          text: "“It says which staff are needed and for how many hours.” is not met: the proposal names one cook and two assistants and a total of 24 hours a day, which is presumably the sum for all three, but it does not say how the hours are divided between them, nor who stands in when somebody is ill, and it states…",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 5, “It says which staff are needed and for how many hours.”, is not met. The proposal names one cook and two assistants and a total of 24 hours a day, which is presumably the sum for all three, but it does not say how the hours are divided between them, nor who stands in when somebody is ill, and it states “work 24 hours a day together”, which may be misread.",
          clause_id: "cl_5",
          check_id: "ck_kitchen5",
          also: [],
          resolution: "this is put right: The hours of each post, and how absences are covered.",
        },
        {
          text: "This is not what its source says: “The school food grant pays 60 percent of the cost of the equipment”.",
          to_do: "Tell Dobby to correct it or leave it out, or accept it.",
          finding: "“Sources support the claims” in Proposal did not pass. 1 claim of 5 not supported. First: Statement 6, “The school food grant pays 60 percent of the cost of the equipment”: the source says otherwise. The passage gives up to 40 percent with a limit of £25,000 from April 2027; 60 percent was the rate for 2026. The passage does support: “From April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000.”",
          clause_id: null,
          check_id: "ck_kitchen8",
          also: [],
          resolution: "every claim says no more than its passages do",
        },
        {
          text: "Sources disagree on something, and “Proposal” does not say so.",
          to_do: "Tell Dobby to give both sides, or accept it as it is.",
          finding: "“Disagreements are shown” in Proposal did not pass. The text does not say that sources disagree: Your own count from spring 2026 and the county's report disagree on how many pupils eat a school lunch.",
          clause_id: null,
          check_id: "ck_kitchen9",
          also: [],
          resolution: "the text gives both sides and says what that means for the conclusion",
        },
        {
          text: "The total in B7 on the sheet “Yearly cost” shows 231,500, and its figures come to 240,323.",
          to_do: "Tell Dobby to correct the total, or accept it.",
          finding: "“Totals add up” in Costs did not pass. 'Yearly cost'!B7 is labelled a total and shows 231500. The numbers add up to 240323.3.",
          clause_id: null,
          check_id: "ck_kitchen10",
          also: [],
          resolution: "each total equals the numbers it is a total of",
        },
        {
          text: "“Costs” does not have the figure for “cost_of_a_meal_cooked” that was agreed for all files.",
          to_do: "Tell Dobby which figure is right, or accept it as it is.",
          finding: "“Shared figures agree everywhere” did not pass. Costs does not have “cost_of_a_meal_cooked” as 3.72 £.",
          clause_id: null,
          check_id: "ck_kitchen11",
          also: [],
          resolution: "every file has the current value of each shared figure",
        },
      ],
      disclosures: [
        "The limits of this job refused: “Ask the landlord about the extraction hood” to j.okafor@holmbridge-estates.example. Nothing was sent.",
        "Dobby assumed: 81 percent of the pupils eat lunch at school. It is the share of the county's schools that cook themselves. At 68 percent, as in your own count from last spring, a meal costs about 26 pence more.",
        "Dobby assumed: Lunch is cooked on 190 school days a year. That is the usual number of school days. If holiday clubs eat as well it is nearer 230, and cooking at school becomes cheaper for each meal.",
        "Dobby assumed: “Old quote 2019.txt” is only background.",
        "The final cost of 1 call is not known yet. It is at most $0.31.",
        "Not every search could be made: 2 failed (“delivered cold lunch primary school price per meal 2026” and “school cook hours per 100 meals staffing guideline”). Where this result says that nothing was found, it may only mean that nobody could look.",
        "Not every page could be opened: 1 stayed closed (“https://lunchbox-direct.example/schools/prices”). Nothing on them was read.",
      ],
      said: "The workbook and the proposal are done. Three things to know. First, I could not find a price for a delivered cold meal; two searches failed and the page of the only supplier I know of did not open, so there are only two columns in the comparison. Second, the share of pupils who eat matters a lot and your own count is lower than the county's, see the disagreement I recorded. Third, I was not allowed to write to the landlord about the hood, so that question is still open. I would also check the grant again before you apply because the guidance changed in October. The wages are based on the pay…",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      guesses,
      sent: [],
      digest: nothingToDigest,
      decided_at: at("09:00:09"),
    },
    brief: {
      version: 1,
      purpose: "A decision of the governors on 21 January 2027.",
      audience: "School governors",
      success: "They can vote on one proposal.",
      clauses: [
        clause(1, "It compares cooking at school, a delivered hot meal and a delivered cold meal.", { words: "Compare cooking ourselves, a delivered hot meal and a delivered cold meal" }),
        clause(2, "It gives the cost of a meal for each way.", { words: "say what a meal costs" }),
        clause(3, "It lists the equipment with prices.", { words: "what equipment we need and what it costs" }),
        clause(4, "It says which grants there are.", { words: "which grants there are" }),
        clause(5, "It says which staff are needed and for how many hours.", { words: "which staff with how many hours" }),
        clause(6, "The workbook holds the calculation behind the proposal.", { words: "I need a workbook with the costs" }),
        clause(7, "Lunch is cooked on 190 school days a year.", {
          origin: "assumed",
          changes: "result",
          why: "That is the usual number of school days. If holiday clubs eat as well it is nearer 230, and cooking at school becomes cheaper for each meal.",
        }),
      ],
    },
    questions: [
      question(1, "May the school put an extraction hood through the roof, or does the landlord have to agree?", {
        why: "Without a hood the kitchen cannot be used. The lease in your files does not say who decides about the roof.",
        options: ["The school may", "The landlord has to agree"],
        changes: "cost",
      }),
      question(2, "How many of the 420 pupils will eat lunch?", {
        why: "It is the share of the county's schools that cook themselves. At 68 percent, as in your own count from last spring, a meal costs about 26 pence more.",
        assumption: "81 percent of the pupils eat lunch at school.",
      }),
    ],
    guesses,
    materials: [files.A, files.B],
    checks: [
      check("kitchen1", 1, "Requirement 1", "failed", {
        method: "review",
        summary: "The proposal compares cooking at school with a delivered hot meal, whereas the delivered cold meal appears only in one sentence that says no price was found; the workbook likewise has two columns and not three. One might accept this as an openly declared gap, but the requirement asks for a comparison of three ways and only two are compared.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "We did not find a price for a delivered cold meal", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen2", 2, "Requirement 2", "passed", {
        method: "review",
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "Assumptions!A3: Share who eat", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen3", 3, "Requirement 3", "passed", {
        method: "review",
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "Assumptions!A3: Share who eat", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen4", 4, "Requirement 4", "passed", {
        method: "review",
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "Assumptions!A3: Share who eat", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen5", 5, "Requirement 5", "failed", {
        method: "review",
        summary: "The proposal names one cook and two assistants and a total of 24 hours a day, which is presumably the sum for all three, but it does not say how the hours are divided between them, nor who stands in when somebody is ill, and it states “work 24 hours a day together”, which may be misread.",
        reviewer: REVIEWER,
        proofs: [
          {
            label: "Where",
            kind: "text",
            content: "We need one cook and two kitchen assistants, who work 24 hours a day together",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("kitchen6", 6, "Requirement 6", "passed", {
        method: "review",
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "Assumptions!A3: Share who eat", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen7", 7, "Requirement 7", "passed", {
        method: "review",
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "Assumptions!A3: Share who eat", deliverable_id: null, version: null, page: null }],
      }),
      check("kitchen8", null, "Sources support the claims", "failed", {
        method: "review",
        deliverable_id: PROPOSAL,
        version: 1,
        summary: "1 claim of 5 not supported. First: Statement 6, “The school food grant pays 60 percent of the cost of the equipment”: the source says otherwise. The passage gives up to 40 percent with a limit of £25,000 from April 2027; 60 percent was the rate for 2026. The passage does support: “From April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000.”",
        reviewer: REVIEWER,
        proofs: [
          {
            label: "Claims",
            kind: "text",
            content: "Statement 6, “The school food grant pays 60 percent of the cost of the equipment”: the source says otherwise. The passage gives up to 40 percent with a limit of £25,000 from April 2027; 60 percent was the rate for 2026. The passage does support: “From April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000.”",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("kitchen9", null, "Disagreements are shown", "failed", {
        deliverable_id: PROPOSAL,
        version: 1,
        summary: "The text does not say that sources disagree: Your own count from spring 2026 and the county's report disagree on how many pupils eat a school lunch.",
        proofs: [
          {
            label: "Your own count from spring 2026 and the county's report disagree on how many pupils eat a school lunch.",
            kind: "table",
            content: `Average over the spring term: 68 percent of the pupils ate a school lunch.	Your count, February to April 2026, delivered meals, 420 pupils
In primary schools that cook on site, 81 percent of the pupils ate a school lunch in 2025.	County report, December 2025, schools that cook themselves, counts a pupil who eats at least three days a week`,
            deliverable_id: null,
            version: null,
            page: null,
          },
          {
            label: "“School lunches in the county 2025” contradicts this statement: A hot meal costs £5.10 delivered (part of: “A hot meal costs £5.10 delivered.”)",
            kind: "table",
            content: `A hot meal costs £5.10 delivered, for schools that order at least 200 meals a day.	Hot meals delivered to schools: prices 2026/27, Greenfield Meals, 2026-09-01
a hot meal costs between £4.20 and £4.60 delivered, for schools that order at least 200 meals a day	The county reports contract prices of £4.20 to £4.60 for schools that order at least as many meals, so the list price of one supplier may overstate what this school would pay and with it the saving.`,
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("kitchen10", null, "Totals add up", "failed", {
        deliverable_id: COSTS,
        version: 1,
        summary: "'Yearly cost'!B7 is labelled a total and shows 231500. The numbers add up to 240323.3.",
        proofs: [
          {
            label: "Totals",
            kind: "text",
            content: "'Yearly cost'!B7 is labelled a total and shows 231500. The numbers add up to 240323.3.",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("kitchen11", null, "Shared figures agree everywhere", "failed", {
        summary: "Costs does not have “cost_of_a_meal_cooked” as 3.72 £.",
        proofs: [
          {
            label: "Differences",
            kind: "text",
            content: "Costs does not have “cost_of_a_meal_cooked” as 3.72 £.\nProposal does not have “cost_of_a_meal_cooked” as 3.72 £.",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
    ],
    deliverables: [
      deliverable(COSTS, "spreadsheet", "Costs", "kitchen-costs.xlsx", [version(1, "09:00:08")]),
      deliverable(PROPOSAL, "document", "Proposal", "kitchen-proposal.md", [version(1, "09:00:08", { page_count: 2 })]),
    ],
    sources: [
      source(1, "Meal count spring 2026.csv", { kind: "file", file_id: files.A.id, private: true, size_chars: 165 }),
      source(2, "Old quote 2019.txt", { kind: "file", file_id: files.B.id, private: true, size_chars: 74 }),
      source(3, "School food grant: guidance for 2027", { publisher: "Department for Schools", published_at: at("2026-10-01 00:00"), url: "https://schools.example/food-grant-2027", size_chars: 298 }),
      source(4, "School lunches in the county 2025", { publisher: "Calder County Council", published_at: at("2025-12-08 00:00"), url: "https://calder.example/school-lunches-2025", size_chars: 416 }),
      source(5, "Kitchen equipment price list 2026", { publisher: "Norbar Catering Supplies", published_at: at("2026-08-15 00:00"), url: "https://norbar.example/price-list", size_chars: 287 }),
      source(6, "Hot meals delivered to schools: prices 2026/27", { publisher: "Greenfield Meals", published_at: at("2026-09-01 00:00"), url: "https://greenfield.example/schools", size_chars: 187 }),
    ],
    claims: [
      claim(1, "A hot meal costs £5.10 delivered", [
        passage(6, "A hot meal costs £5.10 delivered, for schools that order at least 200 meals a day.", {
          start: 48,
          end: 130,
          before: "Hot meals delivered to schools: prices 2026/27\n\n",
          after: " The price includes VAT where a school cannot reclaim it.",
          warnings: ["Precision differs: the passage says “at least”, the claim does not."],
        }),
      ], { deliverable_ids: [PROPOSAL] }),
      claim(2, "If 81 percent of the pupils eat at school, as in primary schools that cook on site", [
        passage(4, "In primary schools that cook on site, 81 percent of the pupils ate a school lunch in 2025.", {
          start: 35,
          end: 125,
          before: "School lunches in the county 2025\n\n",
          after: " In schools with delivered hot meals it was 64 percent. The council counts a pupil who eats at school at least three days a week.",
        }),
      ], { deliverable_ids: [PROPOSAL] }),
      claim(3, "If 81 percent of the pupils eat at school, as in primary schools that cook on site, we serve 64,638 meals a year", [], {
        kind: "calculation",
        working: "420 × 0.81 × 190 = 64,638",
        inputs: [2],
        guesses: ["line 7", "p2"],
        warnings: ["Not in the inputs: the working uses 420, 0.81, 190, which no input states."],
        deliverable_ids: [PROPOSAL],
      }),
      claim(4, "We did not find a price for a delivered cold meal", [], { kind: "unknown", deliverable_ids: [PROPOSAL] }),
      claim(5, "The prices are those of one supplier and are without VAT and without installation", [
        passage(5, "All prices are without VAT and without installation.", {
          start: 235,
          end: 287,
          before: "Extraction hood with fan, 3 metres: £21,500. Hood dishwasher: £9,800. Cold store, 6 square metres: £12,600. Worktops and sinks, set for a school kitchen: £8,900. ",
        }),
      ], { deliverable_ids: [PROPOSAL] }),
      claim(6, "The school food grant pays 60 percent of the cost of the equipment", [
        passage(3, "From April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000 for each school.", {
          start: 38,
          end: 160,
          before: "School food grant: guidance for 2027\n\n",
          after: " Installation, building work and extraction are not covered. In 2026 the grant covered 60 percent.",
          support: "contradicted",
          support_note: "The passage gives up to 40 percent with a limit of £25,000 from April 2027; 60 percent was the rate for 2026. The passage does support: “From April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000.”",
          warnings: ["Precision differs: the passage says “up to”, the claim does not."],
        }),
      ], { warnings: ["Number outside the quote: 60 percent is near the passage but not in it."], deliverable_ids: [PROPOSAL] }),
      claim(7, "Applications close on 26 February 2027", [
        passage(3, "Applications close on 26 February 2027.", { start: 259, end: 298, before: "Installation, building work and extraction are not covered. In 2026 the grant covered 60 percent. " }),
      ], { deliverable_ids: [PROPOSAL] }),
      claim(8, "Wages come to £70,224 a year", [], { kind: "calculation", working: "15.40 × 24 × 190 = 70,224", guesses: ["line 7"], deliverable_ids: [PROPOSAL] }),
    ],
    conflicts: [
      {
        id: "cf_kitchen1",
        summary: "Your own count from spring 2026 and the county's report disagree on how many pupils eat a school lunch.",
        effect: "With 81 percent the fixed costs are spread over more meals. At 68 percent a meal cooked at school would cost roughly 26 pence more and the yearly saving would be smaller, although cooking would probably still be cheaper than having hot meals delivered; the proposal uses 81 percent because cooking on site is expected to raise the share, which is plausible but not certain.",
        claim_ids: ["cm_2"],
        source_ids: ["src_1", "src_4"],
        positions: [
          {
            value: "Average over the spring term: 68 percent of the pupils ate a school lunch.",
            source_id: "src_1",
            deliverable_id: null,
            note: "Your count, February to April 2026, delivered meals, 420 pupils",
          },
          {
            value: "In primary schools that cook on site, 81 percent of the pupils ate a school lunch in 2025.",
            source_id: "src_4",
            deliverable_id: null,
            note: "County report, December 2025, schools that cook themselves, counts a pupil who eats at least three days a week",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
      {
        id: "cf_kitchen2",
        summary: "“School lunches in the county 2025” contradicts this statement: A hot meal costs £5.10 delivered (part of: “A hot meal costs £5.10 delivered.”)",
        effect: "",
        claim_ids: ["cm_1"],
        source_ids: ["src_6", "src_4"],
        positions: [
          {
            value: "A hot meal costs £5.10 delivered, for schools that order at least 200 meals a day.",
            source_id: "src_6",
            deliverable_id: null,
            note: "Hot meals delivered to schools: prices 2026/27, Greenfield Meals, 2026-09-01",
          },
          {
            value: "a hot meal costs between £4.20 and £4.60 delivered, for schools that order at least 200 meals a day",
            source_id: "src_4",
            deliverable_id: null,
            note: "The county reports contract prices of £4.20 to £4.60 for schools that order at least as many meals, so the list price of one supplier may overstate what this school would pay and with it the saving.",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
    ],
    facts: [
      { id: "ft_kitchen1", key: "cost_of_a_meal_cooked", value: "3.72", unit: "£", claim_id: null, deliverable_ids: [PROPOSAL, COSTS], changed_at: at("09:00") },
      { id: "ft_kitchen2", key: "equipment_total", value: "67000", unit: "£", claim_id: null, deliverable_ids: [PROPOSAL, COSTS], changed_at: at("09:00") },
    ],
    actions: [
      action("act_kitchen", "Ask the landlord about the extraction hood", {
        tool: "send_email",
        destination: "j.okafor@holmbridge-estates.example",
        payload: { body: "Dear Ms Okafor, may we put an extraction hood through the roof?", subject: "Roof of the school kitchen" },
        status: "denied",
        proposed_at: at("09:00"),
        decided_by: "your limits",
      }),
    ],
  }),
  contents: [
    content(COSTS, 1, null, {
      media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      sheet: [
        {
          name: "Assumptions",
          rows: [
            ["Assumption", "Value", "Unit"],
            ["Pupils", "420", "pupils"],
            ["Share who eat", "0.81", "share"],
            ["School days a year", "190", "days"],
            ["Ingredients for a meal", "2.35", "£"],
            ["Hourly wage of a cook", "15.4", "£"],
            ["Hours of staff a day", "24", "hours"],
            ["Price of a delivered meal", "5.1", "£"],
            ["Meals a year", "64638", "meals"],
          ],
          formulas: { B9: "=B2*B3*B4" },
          truncated: false,
        },
        {
          name: "Yearly cost",
          rows: [
            ["Line", "Cook at school", "Meals delivered"],
            ["Ingredients", "151899.3", "0"],
            ["Wages", "70224", "0"],
            ["Energy and water", "11800", "0"],
            ["Maintenance", "6400", "0"],
            ["Delivered meals", "0", "329653.8"],
            ["Total", "231500", "329653.8"],
            ["Cost of a meal", "3.58148457563662", "5.1"],
          ],
          formulas: {
            B2: "=Assumptions!B9*Assumptions!B5",
            B3: "=Assumptions!B6*Assumptions!B7*Assumptions!B4",
            C6: "=Assumptions!B9*Assumptions!B8",
            C7: "=SUM(C2:C6)",
            B8: "=B7/Assumptions!B9",
            C8: "=C7/Assumptions!B9",
          },
          truncated: false,
        },
        {
          name: "Equipment",
          rows: [
            ["Item", "Price"],
            ["Combination oven", "14200"],
            ["Extraction hood", "21500"],
            ["Dishwasher", "9800"],
            ["Cold store", "12600"],
            ["Worktops and sinks", "8900"],
            ["Total", "67000"],
          ],
          formulas: { B7: "=SUM(B2:B6)" },
          truncated: false,
        },
      ],
    }),
    content(PROPOSAL, 1, `# Proposal: cook at school from September 2027

**We propose** to build a kitchen and cook ourselves. A meal then costs £3.58 instead of £5.10, which saves about £98,000 a year. The equipment costs £67,000, and a grant pays 60 percent of it.

## What a meal costs

A hot meal costs £5.10 delivered[^c1]. If 81 percent of the pupils eat at school, as in primary schools that cook on site[^c2], we serve 64,638 meals a year[^c3]. We did not find a price for a delivered cold meal[^c4].

## What equipment we need

| Item | Price |
|---|--:|
| Combination oven | £14,200 |
| Extraction hood | £21,500 |
| Dishwasher | £9,800 |
| Cold store | £12,600 |
| Worktops and sinks | £8,900 |
| **Total** | **£67,000** |

The prices are those of one supplier and are without VAT and without installation[^c5].

## Which grant there is

The school food grant pays 60 percent of the cost of the equipment[^c6]. Applications close on 26 February 2027[^c7].

## Who we need

We need one cook and two kitchen assistants, who work 24 hours a day together. Wages come to £70,224 a year[^c8].

## What has to happen

1. The governors decide on 21 January.
2. We apply for the grant by 26 February.
3. We order the equipment in April and cook from September.
`),
  ],
  sourceTexts: {
    src_1: `month,pupils,meals a day,share
February,418,279,0.67
March,420,287,0.68
April,420,290,0.69
Average over the spring term: 68 percent of the pupils ate a school lunch.`,
    src_2: "Quote from 2019 for a serving kitchen: £38,000. Valid until December 2019.",
    src_3: "School food grant: guidance for 2027\n\nFrom April 2027 the grant covers up to 40 percent of the cost of kitchen equipment, to a limit of £25,000 for each school. Installation, building work and extraction are not covered. In 2026 the grant covered 60 percent. Applications close on 26 February 2027.",
    src_4: `School lunches in the county 2025

In primary schools that cook on site, 81 percent of the pupils ate a school lunch in 2025. In schools with delivered hot meals it was 64 percent. The council counts a pupil who eats at school at least three days a week.

In the contracts that schools in the county signed in 2025, a hot meal costs between £4.20 and £4.60 delivered, for schools that order at least 200 meals a day.`,
    src_5: "Kitchen equipment price list 2026\n\nCombination oven, ten trays: £14,200. Extraction hood with fan, 3 metres: £21,500. Hood dishwasher: £9,800. Cold store, 6 square metres: £12,600. Worktops and sinks, set for a school kitchen: £8,900. All prices are without VAT and without installation.",
    src_6: "Hot meals delivered to schools: prices 2026/27\n\nA hot meal costs £5.10 delivered, for schools that order at least 200 meals a day. The price includes VAT where a school cannot reclaim it.",
  },
};
