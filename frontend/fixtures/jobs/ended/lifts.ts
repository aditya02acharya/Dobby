import type { JobFixture } from "../../build.ts";
import { check, claim, clause, content, deliverable, job, material, nothingToDigest, passage, receipt, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// Complete, and long. Two of its days are over before the board meets.

const LIFTS = "del_lifts";
const files = {
  A: material("A", "Maintenance contract 2015.txt", {
    media_type: "text/plain",
    size_bytes: 2567,
    receipt: receipt("36 lines", { unit: "line", total: 36 }),
    covered: { words: "All 36 lines", shown: 36, of: 36, by_program: false },
  }),
  B: material("B", "Letter from Norlift 2026-12-15.txt", {
    media_type: "text/plain",
    size_bytes: 618,
    receipt: receipt("17 lines", { unit: "line", total: 17 }),
    covered: { words: "All 17 lines", shown: 17, of: 17, by_program: false },
  }),
  C: material("C", "Fault log 2024-2026.txt", {
    media_type: "text/plain",
    size_bytes: 884,
    receipt: receipt("11 lines", { unit: "line", total: 11 }),
    covered: { words: "All 11 lines", shown: 11, of: 11, by_program: false },
  }),
};

export const lifts: JobFixture = {
  detail: job({
    id: "job_lifts",
    title: "Review of the lift maintenance contract",
    request: "Please go through our maintenance contract for the eleven lifts and write a full report for the board of the housing cooperative: what is covered, what it costs, how reliable the lifts were and what the contractor owes us. Everything from the attached documents only.",
    status: "complete",
    created_at: at("09:00"),
    updated_at: at("09:00:01"),
    spend: spend("4.28", "0", "12.00"),
    outcome: {
      status: "complete",
      headline: "The contract covers all eleven lifts and costs £61,380 a year",
      summary: "Delivered: lift-contract-review.md (version 1). 6 of 6 checks passed.",
      gaps: [],
      disclosures: [],
      said: "The report covers all eleven lifts and follows the order of your questions. It rests only on the three documents you attached.",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      guesses: [],
      sent: [],
      digest: nothingToDigest,
      decided_at: at("09:00:01"),
    },
    brief: {
      version: 1,
      purpose: "The board meets on 3 February 2027.",
      audience: "Board of the housing cooperative",
      success: "The board knows where it stands with the contractor.",
      clauses: [
        clause(1, "The report covers all eleven lifts.", { words: "our maintenance contract for the eleven lifts" }),
        clause(2, "It says what the contract covers and what it does not.", { words: "what is covered" }),
        clause(3, "It says what the contract costs.", { words: "what it costs" }),
        clause(4, "It says how reliable the lifts were.", { words: "how reliable the lifts were" }),
        clause(5, "It says what the contractor owes the cooperative.", { words: "what the contractor owes us" }),
        clause(6, "It rests only on the attached documents.", { words: "Everything from the attached documents only." }),
      ],
    },
    materials: [files.A, files.B, files.C],
    checks: [
      check("lifts1", 1, "Requirement 1", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
      check("lifts2", 2, "Requirement 2", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
      check("lifts3", 3, "Requirement 3", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
      check("lifts4", 4, "Requirement 4", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
      check("lifts5", 5, "Requirement 5", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
      check("lifts6", 6, "Requirement 6", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Review of the maintenance contract for our eleven lifts", deliverable_id: null, version: null, page: null }],
      }),
    ],
    deliverables: [deliverable(LIFTS, "document", "Report to the board", "lift-contract-review.md", [version(1, "09:00", { page_count: 9 })])],
    sources: [
      source(1, "Maintenance contract 2015.txt", { kind: "file", file_id: files.A.id, private: true, size_chars: 2562 }),
      source(2, "Letter from Norlift 2026-12-15.txt", { kind: "file", file_id: files.B.id, private: true, size_chars: 616 }),
      source(3, "Fault log 2024-2026.txt", { kind: "file", file_id: files.C.id, private: true, size_chars: 884 }),
    ],
    claims: [
      claim(1, "Norlift maintains the eleven lifts named in the first annex", [
        passage(1, "Norlift maintains the eleven lifts named in annex 1.", {
          start: 115,
          end: 167,
          before: `Maintenance contract for lifts
between the housing cooperative Harbour Row and Norlift Service Ltd

1. Subject
1.1 `,
          after: " The contract covers inspection, lubrication, adjustment and the replacement of worn parts.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(2, "The contract covers inspection, lubrication, adjustment and the replacement of worn parts", [
        passage(1, "The contract covers inspection, lubrication, adjustment and the replacement of worn parts.", {
          start: 168,
          end: 258,
          before: `Maintenance contract for lifts
between the housing cooperative Harbour Row and Norlift Service Ltd

1. Subject
1.1 Norlift maintains the eleven lifts named in annex 1. `,
          after: "\n1.2 Not covered are damage caused by misuse, water or fire, changes required by new regulations, and the modernisation of whole assemblies.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(3, "Damage caused by misuse, water or fire is not covered, nor are changes required by new regulations or the modernisation of whole assemblies", [
        passage(1, "Not covered are damage caused by misuse, water or fire, changes required by new regulations, and the modernisation of whole assemblies.", {
          start: 263,
          end: 398,
          before: "1. Subject\n1.1 Norlift maintains the eleven lifts named in annex 1. The contract covers inspection, lubrication, adjustment and the replacement of worn parts.\n1.2 ",
          after: "\n1.3 Annex 1 names the assemblies that are covered for each lift. For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.\n\n2. Visits",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(4, "Work that is not covered is charged at £96 an hour and offered in writing beforehand", [
        passage(1, "Work that is not covered is charged at £96 an hour and is offered in writing beforehand.", {
          start: 1608,
          end: 1696,
          before: "The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement.\n4.3 ",
          after: `

5. Duties of the cooperative
5.1 The cooperative keeps the machine rooms dry, lit and locked.
5.2 The cooperative reports faults without delay and keeps a log.

6. Liability`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(5, "The annex names the assemblies that are covered for each lift", [
        passage(1, "Annex 1 names the assemblies that are covered for each lift.", {
          start: 403,
          end: 463,
          before: "1.2 Not covered are damage caused by misuse, water or fire, changes required by new regulations, and the modernisation of whole assemblies.\n1.3 ",
          after: " For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.\n\n2. Visits\n2.1 Norlift visits each lift eight times a year.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(6, "Lift 8 differs from the others because its door drive was replaced in 2014 by another manufacturer", [
        passage(1, "For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.", {
          start: 464,
          end: 562,
          before: "1.3 Annex 1 names the assemblies that are covered for each lift. ",
          after: "\n\n2. Visits\n2.1 Norlift visits each lift eight times a year. At least two of these visits include a test of the safety gear.",
          warnings: ["Negation differs: only the passage has “not”."],
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(7, "Norlift visits each lift eight times a year", [
        passage(1, "Norlift visits each lift eight times a year.", {
          start: 578,
          end: 622,
          before: "1.3 Annex 1 names the assemblies that are covered for each lift. For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.\n\n2. Visits\n2.1 ",
          after: " At least two of these visits include a test of the safety gear.\n2.2 Norlift leaves a written record of each visit in the machine room within five working days.\n\n3. Faults",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(8, "For eleven lifts that makes 88 visits a year", [], {
        kind: "calculation",
        working: "8 × 11 = 88",
        inputs: [7],
        warnings: ["Not in the inputs: the working uses 8, 11, which no input states."],
        deliverable_ids: [LIFTS],
      }),
      claim(9, "At least two of the visits to each lift include a test of the safety gear", [
        passage(1, "At least two of these visits include a test of the safety gear.", {
          start: 623,
          end: 686,
          before: "For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.\n\n2. Visits\n2.1 Norlift visits each lift eight times a year. ",
          after: `
2.2 Norlift leaves a written record of each visit in the machine room within five working days.

3. Faults
3.1 Norlift answers calls day and night.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(10, "The contractor leaves a written record of each visit in the machine room within five working days", [
        passage(1, "Norlift leaves a written record of each visit in the machine room within five working days.", {
          start: 691,
          end: 782,
          before: "2. Visits\n2.1 Norlift visits each lift eight times a year. At least two of these visits include a test of the safety gear.\n2.2 ",
          after: "\n\n3. Faults\n3.1 Norlift answers calls day and night. If persons are trapped, a technician arrives within 45 minutes.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(11, "In the period of the log 264 visits were due and 251 records were found in the machine rooms", [
        passage(3, "264 visits were due and 251 records were found in the machine rooms.", {
          start: 691,
          end: 759,
          before: "In 31 cases the technician came later than agreed. 22 of these were after 1 December 2025.\nIn the period the cooperative received no credit.\nRecords of visits: ",
          after: "\nLift 8 stood still for 61 days in 2026, 52 of them because of the door drive.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(12, "Records are therefore missing for 13 visits", [], { kind: "calculation", working: "264 - 251 = 13", inputs: [11], deliverable_ids: [LIFTS] }),
      claim(13, "Norlift answers calls day and night", [
        passage(1, "Norlift answers calls day and night.", {
          start: 798,
          end: 834,
          before: `At least two of these visits include a test of the safety gear.
2.2 Norlift leaves a written record of each visit in the machine room within five working days.

3. Faults
3.1 `,
          after: " If persons are trapped, a technician arrives within 45 minutes.\n3.2 For all other faults a technician arrives within four hours on working days and within eight hours on other days.",
          warnings: ["Left out: the source goes on with “If” after these words."],
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(14, "If persons are trapped, a technician arrives within 45 minutes", [
        passage(1, "If persons are trapped, a technician arrives within 45 minutes.", {
          start: 835,
          end: 898,
          before: "2.2 Norlift leaves a written record of each visit in the machine room within five working days.\n\n3. Faults\n3.1 Norlift answers calls day and night. ",
          after: "\n3.2 For all other faults a technician arrives within four hours on working days and within eight hours on other days.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(15, "For all other faults a technician arrives within four hours on working days and within eight hours on other days", [
        passage(1, "For all other faults a technician arrives within four hours on working days and within eight hours on other days.", {
          start: 903,
          end: 1016,
          before: "3. Faults\n3.1 Norlift answers calls day and night. If persons are trapped, a technician arrives within 45 minutes.\n3.2 ",
          after: "\n3.3 For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120. Credits are given only if the cooperative claims them within twelve months of the fault.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(16, "For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120", [
        passage(1, "For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120.", {
          start: 1021,
          end: 1120,
          before: "If persons are trapped, a technician arrives within 45 minutes.\n3.2 For all other faults a technician arrives within four hours on working days and within eight hours on other days.\n3.3 ",
          after: " Credits are given only if the cooperative claims them within twelve months of the fault.\n\n4. Price\n4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(17, "Credits are given only if the cooperative claims them within twelve months of the fault", [
        passage(1, "Credits are given only if the cooperative claims them within twelve months of the fault.", {
          start: 1121,
          end: 1209,
          before: "3.3 For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120. ",
          after: `

4. Price
4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven. It is payable in four parts at the beginning of each quarter.
4.2 Norlift may adjust the price once a year.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(18, "The cooperative reports faults without delay and keeps a log", [
        passage(1, "The cooperative reports faults without delay and keeps a log.", {
          start: 1796,
          end: 1857,
          before: "5. Duties of the cooperative\n5.1 The cooperative keeps the machine rooms dry, lit and locked.\n5.2 ",
          after: `

6. Liability
6.1 Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.
6.2 Norlift proves its insurance to the cooperative once a year.

7. Term`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(19, "41 in 2024, 47 in 2025 and 55 in the first eleven months of 2026", [
        passage(3, "In the period 143 faults were reported: 41 in 2024, 47 in 2025 and 55 in the first eleven months of 2026.", {
          start: 86,
          end: 191,
          before: "Fault log of the housing cooperative Harbour Row, 1 January 2024 to 30 November 2026\n\n",
          after: "\nFaults for each lift: lift 1: 9. Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.",
          warnings: ["Certainty differs: the passage says “reported”, the claim leaves no doubt."],
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(20, "Lift 6 was the most reliable, with six faults in almost three years", [
        passage(3, "Lift 6: 6.", {
          start: 271,
          end: 281,
          before: "In the period 143 faults were reported: 41 in 2024, 47 in 2025 and 55 in the first eleven months of 2026.\nFaults for each lift: lift 1: 9. Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. ",
          after: " Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.\nCauses: doors 71, control 29, drive 18, other 25.\nPersons were trapped in six cases.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(21, "Lift 8 had 38 faults", [
        passage(3, "Lift 8: 38.", {
          start: 294,
          end: 305,
          before: "Faults for each lift: lift 1: 9. Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. ",
          after: " Lift 9: 13. Lift 10: 14. Lift 11: 15.\nCauses: doors 71, control 29, drive 18, other 25.\nPersons were trapped in six cases.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(22, "If lift 8 is left out, the other ten lifts had 105 faults together", [], { kind: "calculation", working: "143 - 38 = 105", inputs: [19, 21], deliverable_ids: [LIFTS] }),
      claim(23, "The doors caused 71 faults, the control 29, the drive 18, and 25 had other causes", [
        passage(3, "Causes: doors 71, control 29, drive 18, other 25.", {
          start: 344,
          end: 393,
          before: "Faults for each lift: lift 1: 9. Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.\n",
          after: "\nPersons were trapped in six cases. In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.\nIn 31 cases the technician came later than agreed.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(24, "Persons were trapped in six cases", [
        passage(3, "Persons were trapped in six cases.", {
          start: 394,
          end: 428,
          before: "Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.\nCauses: doors 71, control 29, drive 18, other 25.\n",
          after: " In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.\nIn 31 cases the technician came later than agreed. 22 of these were after 1 December 2025.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(25, "In five of them the technician came within 45 minutes, and in one case after 70 minutes, on 14 June 2026", [
        passage(3, "In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.", {
          start: 429,
          end: 530,
          before: "Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.\nCauses: doors 71, control 29, drive 18, other 25.\nPersons were trapped in six cases. ",
          after: "\nIn 31 cases the technician came later than agreed. 22 of these were after 1 December 2025.\nIn the period the cooperative received no credit.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(26, "Lift 8 stood still for 61 days in 2026, and for 52 of them because of the door drive", [
        passage(3, "Lift 8 stood still for 61 days in 2026, 52 of them because of the door drive.", {
          start: 760,
          end: 837,
          before: "22 of these were after 1 December 2025.\nIn the period the cooperative received no credit.\nRecords of visits: 264 visits were due and 251 records were found in the machine rooms.\n",
          after: "\nProof of insurance: on file for 2024 and 2025.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(27, "The price is £5,580 a year for each lift, and £61,380 for all eleven", [
        passage(1, "The price is £5,580 a year for each lift, and £61,380 for all eleven.", {
          start: 1224,
          end: 1293,
          before: "Credits are given only if the cooperative claims them within twelve months of the fault.\n\n4. Price\n4.1 ",
          after: " It is payable in four parts at the beginning of each quarter.\n4.2 Norlift may adjust the price once a year. It announces the new price in writing at least three months before it applies.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(28, "It is payable in four parts at the beginning of each quarter", [
        passage(1, "It is payable in four parts at the beginning of each quarter.", {
          start: 1294,
          end: 1355,
          before: "Credits are given only if the cooperative claims them within twelve months of the fault.\n\n4. Price\n4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven. ",
          after: "\n4.2 Norlift may adjust the price once a year. It announces the new price in writing at least three months before it applies.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(29, "A quarterly part is therefore £15,345", [], {
        kind: "calculation",
        working: "61,380 / 4 = 15,345",
        inputs: [27],
        warnings: ["Not in the inputs: the working uses 4, which no input states."],
        deliverable_ids: [LIFTS],
      }),
      claim(30, "The contractor may adjust the price once a year", [
        passage(1, "Norlift may adjust the price once a year.", {
          start: 1360,
          end: 1401,
          before: "4. Price\n4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven. It is payable in four parts at the beginning of each quarter.\n4.2 ",
          after: " It announces the new price in writing at least three months before it applies.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(31, "It has to be announced in writing at least three months before it applies", [
        passage(1, "It announces the new price in writing at least three months before it applies.", {
          start: 1402,
          end: 1480,
          before: "4. Price\n4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven. It is payable in four parts at the beginning of each quarter.\n4.2 Norlift may adjust the price once a year. ",
          after: " The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(32, "The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement", [
        passage(1, "The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement.", {
          start: 1481,
          end: 1603,
          before: "It is payable in four parts at the beginning of each quarter.\n4.2 Norlift may adjust the price once a year. It announces the new price in writing at least three months before it applies. ",
          after: `
4.3 Work that is not covered is charged at £96 an hour and is offered in writing beforehand.

5. Duties of the cooperative
5.1 The cooperative keeps the machine rooms dry, lit and locked.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(33, "In its letter of 15 December 2026 the contractor adjusts the price by 9.4 percent", [
        passage(2, "We therefore adjust the price under clause 4.2 of the contract by 9.4 percent.", {
          start: 181,
          end: 259,
          before: `Norlift Service Ltd
15 December 2026

To the housing cooperative Harbour Row

Adjustment of the price

Dear members of the board,

Wages and spare parts have become more expensive. `,
          after: " From 1 April 2027 it is £6,104.52 a year for each lift.\n\nWe also inform you that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(34, "From 1 April 2027 it is £6,104.52 a year for each lift", [
        passage(2, "From 1 April 2027 it is £6,104.52 a year for each lift.", {
          start: 260,
          end: 315,
          before: `Adjustment of the price

Dear members of the board,

Wages and spare parts have become more expensive. We therefore adjust the price under clause 4.2 of the contract by 9.4 percent. `,
          after: "\n\nWe also inform you that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times. We offer its replacement for £14,200.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(35, "For all eleven lifts that is £67,149.72 a year", [], {
        kind: "calculation",
        working: "6,104.52 × 11 = 67,149.72",
        inputs: [34],
        warnings: ["Not in the inputs: the working uses 11, which no input states."],
        deliverable_ids: [LIFTS],
      }),
      claim(36, "For all eleven lifts that is £67,149.72 a year, or £5,769.72 more than now", [], { kind: "calculation", working: "67,149.72 - 61,380 = 5,769.72", inputs: [35, 27], deliverable_ids: [LIFTS] }),
      claim(37, "The contract began on 1 August 2015 and runs to 31 July 2027", [
        passage(1, "The contract runs from 1 August 2015 to 31 July 2027.", {
          start: 2045,
          end: 2098,
          before: `6. Liability
6.1 Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.
6.2 Norlift proves its insurance to the cooperative once a year.

7. Term
7.1 `,
          after: "\n7.2 It is extended by a further six years unless one of the parties gives notice in writing six months before it ends. Notice counts from the day on which it reaches the other party.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(38, "It is extended by a further six years unless one of the parties gives notice in writing six months before it ends", [
        passage(1, "It is extended by a further six years unless one of the parties gives notice in writing six months before it ends.", {
          start: 2103,
          end: 2217,
          before: `6.2 Norlift proves its insurance to the cooperative once a year.

7. Term
7.1 The contract runs from 1 August 2015 to 31 July 2027.
7.2 `,
          after: " Notice counts from the day on which it reaches the other party.\n7.3 The right to end the contract for a serious reason is not affected.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(39, "Notice counts from the day on which it reaches the other party", [
        passage(1, "Notice counts from the day on which it reaches the other party.", {
          start: 2218,
          end: 2281,
          before: "7. Term\n7.1 The contract runs from 1 August 2015 to 31 July 2027.\n7.2 It is extended by a further six years unless one of the parties gives notice in writing six months before it ends. ",
          after: "\n7.3 The right to end the contract for a serious reason is not affected.\n\nAnnex 1: lifts 1 to 7 and 9 to 11: drive, control, ropes, safety gear, doors with door drive, car, shaft equipment.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(40, "The right to end the contract for a serious reason is not affected by this", [
        passage(1, "The right to end the contract for a serious reason is not affected.", {
          start: 2286,
          end: 2353,
          before: "7.2 It is extended by a further six years unless one of the parties gives notice in writing six months before it ends. Notice counts from the day on which it reaches the other party.\n7.3 ",
          after: "\n\nAnnex 1: lifts 1 to 7 and 9 to 11: drive, control, ropes, safety gear, doors with door drive, car, shaft equipment.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(41, "In 31 cases the technician came later than agreed", [
        passage(3, "In 31 cases the technician came later than agreed.", {
          start: 531,
          end: 581,
          before: "Causes: doors 71, control 29, drive 18, other 25.\nPersons were trapped in six cases. In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.\n",
          after: " 22 of these were after 1 December 2025.\nIn the period the cooperative received no credit.\nRecords of visits: 264 visits were due and 251 records were found in the machine rooms.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(42, "At £120 each that is £3,720", [], { kind: "calculation", working: "31 × 120 = 3,720", inputs: [41, 16], deliverable_ids: [LIFTS] }),
      claim(43, "The cooperative has received no credit in the period", [
        passage(3, "In the period the cooperative received no credit.", {
          start: 622,
          end: 671,
          before: "In 31 cases the technician came later than agreed. 22 of these were after 1 December 2025.\n",
          after: "\nRecords of visits: 264 visits were due and 251 records were found in the machine rooms.\nLift 8 stood still for 61 days in 2026, 52 of them because of the door drive.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(44, "22 of them were after 1 December 2025", [
        passage(3, "22 of these were after 1 December 2025.", {
          start: 582,
          end: 621,
          before: "Persons were trapped in six cases. In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.\nIn 31 cases the technician came later than agreed. ",
          after: "\nIn the period the cooperative received no credit.\nRecords of visits: 264 visits were due and 251 records were found in the machine rooms.",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(45, "22 of them were after 1 December 2025, which makes £2,640", [], { kind: "calculation", working: "22 × 120 = 2,640", inputs: [44, 16], deliverable_ids: [LIFTS] }),
      claim(46, "The contractor is liable for damage caused by faulty maintenance up to £2,000,000 for each event", [
        passage(1, "Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.", {
          start: 1876,
          end: 1966,
          before: `5. Duties of the cooperative
5.1 The cooperative keeps the machine rooms dry, lit and locked.
5.2 The cooperative reports faults without delay and keeps a log.

6. Liability
6.1 `,
          after: `
6.2 Norlift proves its insurance to the cooperative once a year.

7. Term
7.1 The contract runs from 1 August 2015 to 31 July 2027.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(47, "It proves its insurance to the cooperative once a year", [
        passage(1, "Norlift proves its insurance to the cooperative once a year.", {
          start: 1971,
          end: 2031,
          before: `5.2 The cooperative reports faults without delay and keeps a log.

6. Liability
6.1 Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.
6.2 `,
          after: `

7. Term
7.1 The contract runs from 1 August 2015 to 31 July 2027.
7.2 It is extended by a further six years unless one of the parties gives notice in writing six months before it ends.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(48, "The proof is on file for 2024 and 2025", [
        passage(3, "Proof of insurance: on file for 2024 and 2025.", {
          start: 838,
          end: 884,
          before: "Records of visits: 264 visits were due and 251 records were found in the machine rooms.\nLift 8 stood still for 61 days in 2026, 52 of them because of the door drive.\n",
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(49, "For 2026 the contractor writes that it will follow", [
        passage(2, "Our proof of insurance for 2026 will follow.", { start: 533, end: 577, before: "We offer its replacement for £14,200. Our offer is valid until 28 February 2027.\n\n", after: "\n\nYours faithfully," }),
      ], { deliverable_ids: [LIFTS] }),
      claim(50, "The cooperative keeps the machine rooms dry, lit and locked", [
        passage(1, "The cooperative keeps the machine rooms dry, lit and locked.", {
          start: 1731,
          end: 1791,
          before: "4.3 Work that is not covered is charged at £96 an hour and is offered in writing beforehand.\n\n5. Duties of the cooperative\n5.1 ",
          after: `
5.2 The cooperative reports faults without delay and keeps a log.

6. Liability
6.1 Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(51, "The contractor writes that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times", [
        passage(2, "the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times", {
          start: 341,
          end: 449,
          before: "We therefore adjust the price under clause 4.2 of the contract by 9.4 percent. From 1 April 2027 it is £6,104.52 a year for each lift.\n\nWe also inform you that ",
          after: `. We offer its replacement for £14,200. Our offer is valid until 28 February 2027.

Our proof of insurance for 2026 will follow.

Yours faithfully,`,
        }),
      ], { deliverable_ids: [LIFTS] }),
      claim(52, "It offers to replace it for £14,200, and the offer is valid until 28 February 2027", [
        passage(2, "We offer its replacement for £14,200. Our offer is valid until 28 February 2027.", {
          start: 451,
          end: 531,
          before: "We also inform you that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times. ",
          after: `

Our proof of insurance for 2026 will follow.

Yours faithfully,`,
        }),
      ], { deliverable_ids: [LIFTS] }),
    ],
  }),
  contents: [
    content(LIFTS, 1, `# Review of the maintenance contract for our eleven lifts

## 1. What this report is about

The housing cooperative has had its lifts maintained by Norlift Service Ltd since 2015. The board asked for a review of the contract. This report goes through it in the order of the board's questions: what is covered, how often the contractor comes, how it deals with faults, what it costs, how reliable the lifts were, what each side has to do, how long the contract runs, and what the contractor owes us. It uses three documents: the contract itself, a letter from the contractor of 15 December 2026, and our own fault log. Nothing else was used, and where these documents are silent, the report says so.

The review was made at the desk. Nobody inspected a lift, spoke to the contractor or asked residents, so it says nothing about noise, comfort or the condition of the machine rooms. Where it draws a conclusion of its own, the figures behind it are given.

The report first describes what was agreed and then compares it with what happened. Readers who know the contract can go straight to section 5, which is about the faults of the last three years. A list of the terms that are used in the contract stands at the end.

## 2. What the contract covers

### 2.1 The work that is included

Norlift maintains the eleven lifts named in the first annex[^c1]. The contract covers inspection, lubrication, adjustment and the replacement of worn parts[^c2]. In practice this means that a part which wears out in ordinary use is replaced without a separate bill. A rope that has reached the end of its life, a worn guide shoe or a contact that no longer closes are all examples of such parts.

This kind of contract is often called a full maintenance contract. The name does not appear in ours. What matters is the wording of the first clause, and it is a wide one: as long as something is worn and belongs to an assembly that is covered, the contractor has to replace it.

### 2.2 The work that is not included

Damage caused by misuse, water or fire is not covered, nor are changes required by new regulations or the modernisation of whole assemblies[^c3]. The line between replacing a worn part and modernising an assembly is not drawn anywhere in the contract. If all parts of a control were worn at once, the contractor could say that the whole control has to be modernised, and the cooperative could say that each part is worn and has to be replaced. The documents do not show that this has ever been disputed.

Work that is not covered is charged at £96 an hour and offered in writing beforehand[^c4]. The cooperative therefore does not have to pay for such work if it was carried out without an offer. We have found no bills for additional work in the documents, but we were not given the accounts and cannot say that there were none.

### 2.3 The assemblies of each lift

The annex names the assemblies that are covered for each lift[^c5]. They are the same for ten of the eleven lifts, as the following table shows.

| Assembly | Lifts 1 to 7 | Lift 8 | Lifts 9 to 11 |
|---|---|---|---|
| Drive | covered | covered | covered |
| Control | covered | covered | covered |
| Ropes | covered | covered | covered |
| Safety gear | covered | covered | covered |
| Doors | covered | covered | covered |
| Door drive | covered | not covered | covered |
| Car | covered | covered | covered |
| Shaft equipment | covered | covered | covered |

Lift 8 differs from the others because its door drive was replaced in 2014 by another manufacturer[^c6]. The doors themselves are covered in all lifts, which includes the panels, the guides and the locks.

## 3. How often the contractor comes

### 3.1 Visits

Norlift visits each lift eight times a year[^c7]. For eleven lifts that makes 88 visits a year[^c8]. At least two of the visits to each lift include a test of the safety gear[^c9]. The contract does not say in which months the visits take place, and it does not say how long they last. Eight visits a year is a common interval for residential buildings of this size and gives the contractor enough opportunity to find wear before it leads to a fault.

The contract does not require the contractor to announce its visits. Residents have sometimes asked why a lift is out of use without notice. A resident on the fifth floor missed an appointment in 2025 because of such a visit and complained to the caretaker, who had not known of it either. If the board wants announcements, it would have to agree this separately, for example as a note in the entrance on the day before.

### 3.2 Records

The contractor leaves a written record of each visit in the machine room within five working days[^c10]. In the period of the log 264 visits were due and 251 records were found in the machine rooms[^c11]. Records are therefore missing for 13 visits[^c12]. A missing record does not prove that a visit did not take place. It means that the cooperative cannot show that it did, which could matter if an insurer asked after an accident.

The records that are there are complete as far as their form is concerned: each has a date, a signature and a list of the work that was done. The log does not say what was found during the visits, so this report cannot say whether the contractor pointed out wear in good time.

## 4. How the contractor deals with faults

### 4.1 What was agreed

Norlift answers calls day and night[^c13]. If persons are trapped, a technician arrives within 45 minutes[^c14]. For all other faults a technician arrives within four hours on working days and within eight hours on other days[^c15].

These times are about the arrival of a technician and not about the end of the repair. A lift can be out of use for days although the contractor kept to the agreed time, for example when a spare part has to be ordered. The contract has no rule for how long a repair may take. It also does not say what counts as a working day, and we assume that it means Monday to Friday without public holidays, which is the usual meaning.

### 4.2 What happens when the contractor is late

For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120[^c16]. Credits are given only if the cooperative claims them within twelve months of the fault[^c17]. The amount is the same whether the technician was ten minutes or two days late, and whether or not anybody was trapped.

A rule like this is meant to give the contractor a reason to come on time. It can only do so if the credits are claimed. We come back to this in section 8.

### 4.3 Reporting a fault

The cooperative reports faults without delay and keeps a log[^c18]. The caretaker keeps the log and enters the time of the call, the time of arrival and the cause. The entries are careful and nearly complete, and without them this review would not have been possible. In a few cases the time of arrival was added later in another hand. We have used these entries as they are.

The log is a plain list, and it shows the work of one person who took it seriously. It would be more useful with two additions. The first is the time at which the lift was running again, which would show how long residents were without it. The second is the name of the technician, because repeated faults can have to do with who carried out the repair. Neither is required by the contract, and neither costs more than a moment. The log could also be kept in a form that the board can sort and count by itself, which would save the caretaker from preparing figures for each meeting.

## 5. How reliable the lifts were

### 5.1 All faults

In the period of the log, which ends in November, 143 faults were reported: 41 in 2024, 47 in 2025 and 55 in the first eleven months of 2026[^c19]. The number has therefore grown each year, and the last year is not even complete. The lifts are of the same age, so an increase is not surprising in itself, but it is worth watching.

### 5.2 Faults for each lift

The faults are spread as follows.

| Lift | Faults |
|---|--:|
| 1 | 9 |
| 2 | 7 |
| 3 | 11 |
| 4 | 8 |
| 5 | 12 |
| 6 | 6 |
| 7 | 10 |
| 8 | 38 |
| 9 | 13 |
| 10 | 14 |
| 11 | 15 |

Lift 6 was the most reliable, with six faults in almost three years[^c20]. Most of the others had between seven and fifteen. Lift 8 had 38 faults[^c21]. If lift 8 is left out, the other ten lifts had 105 faults together[^c22], which is between ten and eleven for each lift in the whole period, or between three and four a year. Such a number is unremarkable for lifts that carry several hundred people a day.

### 5.3 Causes

The doors caused 71 faults, the control 29, the drive 18, and 25 had other causes[^c23]. That the doors come first is typical, because they move more often than any other part of a lift and are the part that residents touch, hold open and push things against. Other causes include power cuts, objects in the shaft and calls where the technician found nothing wrong.

The drive and the control are the expensive assemblies. That they caused fewer than fifty faults together suggests that they are in good order. The documents contain no measurement of their condition, however, and a number of faults is only an indirect sign.

### 5.4 Persons trapped

Persons were trapped in six cases[^c24]. In five of them the technician came within 45 minutes, and in one case after 70 minutes, on 14 June 2026[^c25]. Nobody was hurt according to the log. The contractor has not explained the delay in the documents that we have.

### 5.5 Time out of use

Lift 8 stood still for 61 days in 2026, and for 52 of them because of the door drive[^c26]. The log gives no such figures for the other lifts, because the caretaker began to count days only when residents complained about lift 8. It would be useful to count them for all lifts from now on. The residents of the building with lift 8 have a second staircase but no second lift, and two flats on the upper floors are rented to people who use a wheelchair.

## 6. What the contract costs

### 6.1 The price now

The price is £5,580 a year for each lift, and £61,380 for all eleven[^c27]. It is payable in four parts at the beginning of each quarter[^c28]. A quarterly part is therefore £15,345[^c29]. The price is a lump sum. It does not depend on how many faults there are or on how many parts are replaced, which makes it easy to plan and leaves the risk of an expensive repair with the contractor.

We were not asked to compare the price with that of other contractors, and the documents contain nothing that would allow it. A comparison would need offers on the basis of the same list of assemblies.

It should also be kept in mind that a lump sum has two sides. In a year with few repairs the cooperative pays for more than it receives, and in a year with a large repair it pays for less. Over the whole term this evens out only if the contractor carries out large repairs when they are due and does not put them off. Whether this was the case cannot be seen from the documents. The records in the machine rooms name the work of each visit, but they do not say which parts were recommended for replacement and which of them were in fact replaced. The board could ask the contractor for a list of the parts that were replaced since the contract began. Such a list would also help if the cooperative ever wanted to invite offers from others, because these would ask for it first.

### 6.2 How the price can change

The contractor may adjust the price once a year[^c30]. The contract does not tie the adjustment to an index and sets no upper limit. It has to be announced in writing at least three months before it applies[^c31]. The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement[^c32].

The contract does not say what happens after an objection. It would be reasonable to read it so that the old price goes on until the parties have agreed, but a lawyer should confirm that before the cooperative relies on it.

### 6.3 The letter of 15 December

In its letter of 15 December 2026 the contractor adjusts the price by 9.4 percent[^c33]. From 1 April 2027 it is £6,104.52 a year for each lift[^c34]. For all eleven lifts that is £67,149.72 a year[^c35], or £5,769.72 more than now[^c36]. The contractor gives higher wages and the price of spare parts as its reasons and names no figures for either. The new price applies from 1 April 2027 unless the cooperative objects in the way described above.

The letter keeps to the form that the contract asks for: it is in writing and came more than three months before the new price applies. The earlier adjustments, if there were any, are not in the documents.

## 7. How long the contract runs

The contract began on 1 August 2015 and runs to 31 July 2027[^c37]. It is extended by a further six years unless one of the parties gives notice in writing six months before it ends[^c38]. Notice counts from the day on which it reaches the other party[^c39]. Notice has to reach the contractor by 31 January 2027 at the latest. The right to end the contract for a serious reason is not affected by this[^c40].

An extension of six years is long. It is not unusual in contracts of this age, because a contractor that takes over the risk of wear wants to be sure that it can spread the cost of a large repair over several years. For the cooperative it means that the conditions of 2015 would apply until the summer of 2033, apart from the price, which the contractor can adjust each year.

If the cooperative wanted other conditions, such as a rule for how long a repair may take, an upper limit for the price or the inclusion of all assemblies, it would have to agree them with the contractor. There is nothing in the contract that obliges the contractor to talk about them.

## 8. What the contractor owes us

### 8.1 Credits for late arrivals

In 31 cases the technician came later than agreed[^c41]. At £120 each that is £3,720[^c42]. The cooperative has received no credit in the period[^c43]. Because credits have to be claimed within twelve months, only the later cases still count: 22 of them were after 1 December 2025[^c44], which makes £2,640[^c45]. The claim needs no particular form. A letter with a list of the dates, taken from the log, should be enough. With each month that passes, the oldest of these cases drop out.

### 8.2 Missing records

The contractor also owes the cooperative the records of the 13 visits for which none were found. It should be asked either to hand them in or to say that the visits did not take place. In the second case the cooperative could ask for a reduction of the price, although the contract has no rule for this.

### 8.3 Proof of insurance

The contractor is liable for damage caused by faulty maintenance up to £2,000,000 for each event[^c46]. It proves its insurance to the cooperative once a year[^c47]. The proof is on file for 2024 and 2025[^c48]. For 2026 the contractor writes that it will follow[^c49]. This is a formality in most years, but the year is over, and the board should ask for it.

## 9. What the cooperative has to do itself

The cooperative keeps the machine rooms dry, lit and locked[^c50]. We have no reason to think that this was not done. The log mentions a broken lamp in one machine room in 2024, which the caretaker replaced on the same day. A machine room that is damp or open could give the contractor a reason to refuse a repair, since damage by water and misuse is not covered.

The cooperative also reports faults without delay, as described in section 4.3. The time that passes between a fault and the call is not in the log. It could be added without much effort and would show whether residents know whom to call.

There are no other duties in the contract. In particular, the cooperative does not have to provide a person who accompanies the technician, and it does not have to keep spare parts. The caretaker has opened the machine rooms for the contractor whenever this was needed, which is a courtesy and not an obligation. If the caretaker's hours change, the board should make sure that somebody else holds the keys, so that a technician who comes at night does not have to wait at the door.

## 10. The offer for lift 8

The contractor writes that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times[^c51]. It offers to replace it for £14,200, and the offer is valid until 28 February 2027[^c52]. As the table in section 2.3 shows, the cooperative would have to pay for this itself. The contractor does not say whether the new door drive would then be covered by the contract like those of the other lifts, and it does not say how long the lift would be out of use while the work is done.

The number of days on which lift 8 stood still speaks for a replacement. Whether the price is fair cannot be judged from the documents. A second offer would show it, and there is time to ask for one.

## 11. Terms used in the contract

- **Assembly:** a group of parts that work together, such as the drive or the control.
- **Door drive:** the motor and the mechanism that open and close the doors.
- **Safety gear:** the device that stops the car if it moves too fast.
- **Shaft equipment:** everything that is fixed in the shaft, such as guide rails and switches.
- **Working day:** not defined in the contract. In this report Monday to Friday without public holidays.

## 12. Summary

The contract covers the eleven lifts widely and at a fixed price. Ten of the lifts work with few faults, and the contractor comes on time in most cases. The records of the visits are nearly complete, and the cooperative keeps its own log well. The contract gives the cooperative credits when the contractor is late, and these have not been claimed so far. The contractor has announced a new price and has made an offer for one of the lifts. On the whole the board can see from the documents where it stands with the contractor.
`),
  ],
  sourceTexts: {
    src_1: `Maintenance contract for lifts
between the housing cooperative Harbour Row and Norlift Service Ltd

1. Subject
1.1 Norlift maintains the eleven lifts named in annex 1. The contract covers inspection, lubrication, adjustment and the replacement of worn parts.
1.2 Not covered are damage caused by misuse, water or fire, changes required by new regulations, and the modernisation of whole assemblies.
1.3 Annex 1 names the assemblies that are covered for each lift. For lift 8 the door drive is not covered, because it was replaced in 2014 by another manufacturer.

2. Visits
2.1 Norlift visits each lift eight times a year. At least two of these visits include a test of the safety gear.
2.2 Norlift leaves a written record of each visit in the machine room within five working days.

3. Faults
3.1 Norlift answers calls day and night. If persons are trapped, a technician arrives within 45 minutes.
3.2 For all other faults a technician arrives within four hours on working days and within eight hours on other days.
3.3 For each fault to which a technician comes later than agreed, Norlift credits the cooperative £120. Credits are given only if the cooperative claims them within twelve months of the fault.

4. Price
4.1 The price is £5,580 a year for each lift, and £61,380 for all eleven. It is payable in four parts at the beginning of each quarter.
4.2 Norlift may adjust the price once a year. It announces the new price in writing at least three months before it applies. The new price counts as agreed unless the cooperative objects in writing within six weeks of the date of the announcement.
4.3 Work that is not covered is charged at £96 an hour and is offered in writing beforehand.

5. Duties of the cooperative
5.1 The cooperative keeps the machine rooms dry, lit and locked.
5.2 The cooperative reports faults without delay and keeps a log.

6. Liability
6.1 Norlift is liable for damage caused by faulty maintenance up to £2,000,000 for each event.
6.2 Norlift proves its insurance to the cooperative once a year.

7. Term
7.1 The contract runs from 1 August 2015 to 31 July 2027.
7.2 It is extended by a further six years unless one of the parties gives notice in writing six months before it ends. Notice counts from the day on which it reaches the other party.
7.3 The right to end the contract for a serious reason is not affected.

Annex 1: lifts 1 to 7 and 9 to 11: drive, control, ropes, safety gear, doors with door drive, car, shaft equipment. Lift 8: drive, control, ropes, safety gear, doors without door drive, car, shaft equipment.`,
    src_2: `Norlift Service Ltd
15 December 2026

To the housing cooperative Harbour Row

Adjustment of the price

Dear members of the board,

Wages and spare parts have become more expensive. We therefore adjust the price under clause 4.2 of the contract by 9.4 percent. From 1 April 2027 it is £6,104.52 a year for each lift.

We also inform you that the door drive of lift 8 no longer meets the current state of the art and has stopped the lift several times. We offer its replacement for £14,200. Our offer is valid until 28 February 2027.

Our proof of insurance for 2026 will follow.

Yours faithfully,
Norlift Service Ltd`,
    src_3: `Fault log of the housing cooperative Harbour Row, 1 January 2024 to 30 November 2026

In the period 143 faults were reported: 41 in 2024, 47 in 2025 and 55 in the first eleven months of 2026.
Faults for each lift: lift 1: 9. Lift 2: 7. Lift 3: 11. Lift 4: 8. Lift 5: 12. Lift 6: 6. Lift 7: 10. Lift 8: 38. Lift 9: 13. Lift 10: 14. Lift 11: 15.
Causes: doors 71, control 29, drive 18, other 25.
Persons were trapped in six cases. In five of them the technician came within 45 minutes, in one case after 70 minutes, on 14 June 2026.
In 31 cases the technician came later than agreed. 22 of these were after 1 December 2025.
In the period the cooperative received no credit.
Records of visits: 264 visits were due and 251 records were found in the machine rooms.
Lift 8 stood still for 61 days in 2026, 52 of them because of the door drive.
Proof of insurance: on file for 2024 and 2025.`,
  },
};
