import type { JobFixture } from "../../build.ts";
import { check, claim, clause, content, deliverable, job, nothingToDigest, passage, quoted, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// A picture in two formats and its notes. A strong model is not in it, and nothing says where it belongs.
// Every name and figure is invented.

const PICTURE = "del_gap";
const SAME = "del_gap_svg";
const NOTES = "del_gap_notes";

const notes = `# Notes on the graph

The graph shows the best score so far on the capabilities index in each group. On 30 December 2026 the best closed model stands at 170.4[^c1] and the best open-weights model at 155.1[^c2]. The gap is 15.3 points[^c3].

## Which models are in it

Models in the category “Other” are not in the graph.
`;

const unplaced = (id: string, deliverableId: string) =>
  check(id, null, "Stands up to a critical reader", "could_not_run", {
    method: "review",
    deliverable_id: deliverableId,
    version: 1,
    summary: "The reviewer objected, but pointed to words that are not in the file, so nothing could be confirmed.",
    attempts: 2,
    reviewer: REVIEWER,
  });

const closed = "M90 405H220V350H382V311H512V254H675V208H805V153H870";
const open = "M90 474H285V429H448V388H610V333H740V284H870";
/** Where a line rises, a dot. */
const dots = (path: string) => Array.from(path.matchAll(/(?:M|H)(\d+)(?: |V)(\d+)/g), ([, x, y]) => `<circle cx="${x}" cy="${y}" r="5" stroke="none"/>`).join("");
const line = (path: string, colour: string) => `<g stroke="${colour}" fill="${colour}"><path d="${path}" fill="none" stroke-width="3.5"/>${dots(path)}</g>`;
const scores = [130, 140, 150, 160, 170].map((score, index) => `<path d="M90 ${500 - index * 86}H870" stroke="#dfe4e7"/><text x="78" y="${505 - index * 86}" text-anchor="end">${score}</text>`);
const months = ["Dec 2024", "Jun 2025", "Dec 2025", "Jun 2026", "Dec 2026"].map((month, index) => `<text x="${90 + index * 195}" y="528" text-anchor="middle">${month}</text>`);

const picture = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -20 1000 580" width="1000" height="580" font-family="sans-serif" font-size="16" fill="#465159"><rect y="-20" width="1000" height="580" fill="#fff"/><text x="40" y="34" font-size="30" font-weight="700" fill="#14233f">Open-weights models still trail the closed frontier</text><text x="40" y="62" font-size="17">Best score so far in each group, December 2024 to December 2026</text>${[...scores, ...months].join("")}${line(closed, "#14233f")}${line(open, "#1f8fc4")}<text x="504" y="238" text-anchor="end" font-weight="700" fill="#14233f">Best closed model</text><text x="614" y="359" font-weight="700" fill="#1a76a3">Best open-weights model</text><path d="M895 153V284M888 153h14M888 284h14" stroke="#14233f" stroke-width="2"/><text x="910" y="212" font-size="18" fill="#14233f">Gap<tspan x="910" dy="22" font-weight="700">15.3 pts</tspan></text><text x="40" y="552" font-size="13">Made-up figures</text></svg>`;

export const chart: JobFixture = {
  detail: job({
    id: "job_chart",
    title: "Gap between closed and open-weights models",
    request: "Make me a graph of the gap between the best closed and the best open-weights models over the last two years.",
    status: "partial",
    created_at: at("09:00"),
    spend: spend("1.12", "0", "12.00"),
    outcome: {
      status: "partial",
      headline: "“It shows the gap between the best closed and the best open-weights model.” is not met: the comparison excludes a model that scores above the best closed one.",
      summary: "Delivered: gap.png, gap.svg and gap-notes.md. 2 of 5 checks passed.",
      gaps: [
        {
          text: "“It shows the gap between the best closed and the best open-weights model.” is not met: the comparison excludes a model that scores above the best closed one.",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "The comparison excludes Model K (173.2), which scores above the reported closed leader (170.4), without explaining whether its weights are open or closed.",
          clause_id: "cl_1",
          check_id: "ck_chart1",
          also: [],
          resolution: "this is put right: Say on the graph why Model K is not in it, or include it and update the gap.",
        },
        ...["ck_chart4", "ck_chart5"].map((id) => ({
          text: "“Stands up to a critical reader” could not be checked, so it may not hold.",
          to_do: "Check it again, or accept it as it is.",
          finding: "The reviewer objected, but pointed to words that are not in the file, so nothing could be confirmed.",
          clause_id: null,
          check_id: id,
          also: [],
          resolution: "a reviewer can say where, or a person accepts it",
        })),
      ],
      disclosures: [
        "1 cited page states no date, so nobody can tell whether your limit on dates was kept there.",
        "Not every page could be opened: 2 stayed closed (“https://index.example/data/scores.csv” and “https://index.example/data/models.csv”). Nothing on them was read.",
      ],
      said: "The graph is there as PNG and SVG, with notes. The index itself publishes an average gap of 8 points over the two years. That is another measure than the gap today, which the graph shows.",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("09:14"),
    },
    brief: {
      version: 1,
      purpose: "See how far open-weights models are behind.",
      audience: "You",
      success: "The gap can be read off the graph.",
      clauses: [
        clause(1, "It shows the gap between the best closed and the best open-weights model.", { words: "the gap between the best closed and the best open-weights models" }),
        clause(2, "It covers the last two years.", { words: "over the last two years" }),
        clause(3, "It is a graph.", { words: "Make me a graph" }),
      ],
    },
    checks: [
      check("chart1", 1, "Requirement 1", "failed", {
        method: "review",
        summary: "The comparison excludes Model K (173.2), which scores above the reported closed leader (170.4), without explaining whether its weights are open or closed.",
        reviewer: REVIEWER,
        proofs: [quoted("Models in the category “Other” are not in the graph.", NOTES, 1)],
      }),
      check("chart2", 2, "Requirement 2", "passed", { method: "review", summary: "The axis runs from December 2024 to December 2026.", reviewer: REVIEWER }),
      check("chart3", 3, "Requirement 3", "passed", { method: "review", summary: "It is a line graph.", reviewer: REVIEWER }),
      unplaced("chart4", PICTURE),
      unplaced("chart5", SAME),
    ],
    deliverables: [
      deliverable(PICTURE, "design", "Graph of the gap", "gap.png", [version(1, "09:12", { page_count: 1 })], { media_type: "image/png" }),
      deliverable(SAME, "design", "Graph of the gap", "gap.svg", [version(1, "09:12", { page_count: 1 })], { media_type: "image/svg+xml", same_as: PICTURE }),
      deliverable(NOTES, "document", "Notes on the graph", "gap-notes.md", [version(1, "09:13", { page_count: 1 })]),
    ],
    sources: [
      source(1, "Capabilities index: table of models", { publisher: "The index", published_at: at("2026-12-18 00:00"), url: "https://index.example/models" }),
      source(2, "How the index sorts models", { publisher: "The index", url: "https://index.example/method" }),
      source(3, "How far behind are open weights?", { publisher: "The index", published_at: at("2026-11-20 00:00"), url: "https://index.example/gap" }),
    ],
    claims: [
      claim(1, "The best closed model stands at 170.4", [passage(1, "Model A, 170.4, category: Closed")], { deliverable_ids: [NOTES] }),
      claim(2, "The best open-weights model stands at 155.1", [passage(1, "Model F, 155.1, category: Open weights")], { deliverable_ids: [NOTES] }),
      claim(3, "The gap is 15.3 points", [], { kind: "calculation", working: "170.4 − 155.1 = 15.3", inputs: [1, 2], deliverable_ids: [NOTES] }),
    ],
  }),
  contents: [
    content(PICTURE, 1, null, { media_type: "image/png" }),
    content(SAME, 1, null, { media_type: "image/svg+xml" }),
    content(NOTES, 1, notes),
  ],
  pictures: { [PICTURE]: picture, [SAME]: picture },
  sourceTexts: {
    src_1: `Capabilities index: table of models

Model K, 173.2, category: Other, access: limited
Model A, 170.4, category: Closed
Model F, 155.1, category: Open weights`,
    src_2: `How the index sorts models

Closed: the weights are not published. Open weights: anybody can download them. Other: models whose weights are not described by the developer.`,
    src_3: `How far behind are open weights?

Averaged over the last two years, the best open-weights model was 8 points behind the best closed one.`,
  },
};
