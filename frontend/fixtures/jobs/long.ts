import { check, claim, clause, content, deliverable, job, nothingToDigest, passage, source, spend, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// As long as a deliverable gets: about 60 pages with 150 claims, from 30 sources.

const CLAIMS = 150;
const SOURCES = 30;
const depots = ["Ferrow Lane", "Tollgate", "Harle Road", "Marsh Road", "Canal Street"];

const factOf = (number: number) =>
  `${depots[number % depots.length]} had ${40 + ((number * 7) % 53)} vehicles older than ${8 + (number % 7)} years at the count of ${1 + (number % 28)} March`;

const plain =
  "The figure matters for the order in which vehicles are replaced, because an older vehicle costs more to keep and is more often off the road. " +
  "The workshop keeps the same record in every depot, so the depots can be compared. Where a vehicle moved between depots during the year it is counted once, at the depot where it ended the year. " +
  "A vehicle that waits for parts counts as off the road from the day it is reported, and not from the day the workshop looks at it.";

/** Two paragraphs around each claim, a heading for every fifth and a table for every fifteenth. */
const sections = Array.from({ length: CLAIMS }, (_, index) => {
  const number = index + 1;
  return [
    number % 5 === 1 ? `## ${Math.ceil(number / 5)}. Renewal at ${depots[Math.ceil(number / 5) % depots.length]}` : "",
    `${factOf(number)}[^c${number}]. ${plain}`,
    number % 15 === 0 ? `| Year | Vehicles | Cost |\n|---|--:|--:|\n${[2024, 2025, 2026].map((year) => `| ${year} | ${number + year - 2000} | £${number * 11},000 |`).join("\n")}` : "",
    plain,
  ];
});
const text = ["# Fleet renewal, 2027 to 2036", ...sections.flat()].filter(Boolean).join("\n\n");

export const longReport: JobFixture = {
  detail: job({
    id: "job_long",
    title: "Fleet renewal, 2027 to 2036",
    request: "A full plan for renewing the fleet, with every figure traced to our records.",
    status: "complete",
    created_at: at("2026-12-02 09:00"),
    spend: spend("9.12", "0", "20.00"),
    outcome: {
      status: "complete",
      headline: "A plan for ten years. Every figure is traced to a record of the workshop.",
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
      decided_at: at("2026-12-02 15:20"),
    },
    brief: {
      version: 1,
      purpose: "So that the capital budget can be set.",
      audience: "The board",
      success: "Every figure can be traced.",
      clauses: [clause(1, "A plan for renewing the fleet over ten years."), clause(2, "Every figure is traced to a record.")],
    },
    sources: Array.from({ length: SOURCES }, (_, index) =>
      source(index + 1, `Workshop record ${index + 1}`, { kind: "file", private: true, retrieved_at: at("2026-12-02 09:30") }),
    ),
    claims: Array.from({ length: CLAIMS }, (_, index) =>
      claim(index + 1, factOf(index + 1), [passage((index % SOURCES) + 1, factOf(index + 1), { locator: `Page ${1 + (index % 12)}` })], {
        deliverable_ids: ["del_long"],
      }),
    ),
    checks: [
      check("long_plan", 1, "The plan covers ten years", "passed"),
      check("long_traced", 2, "Every figure has a passage behind it", "passed", { deliverable_id: "del_long", version: 1 }),
    ],
    deliverables: [deliverable("del_long", "document", "Plan", "fleet-renewal.md", [version(1, "2026-12-02 15:10")])],
  }),
  contents: [content("del_long", 1, text)],
};
