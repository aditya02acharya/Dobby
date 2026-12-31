import type { JobFixture } from "../../build.ts";
import { check, claim, clause, content, deliverable, job, nothingToDigest, passage, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// Two sources give another opening date, and the note gives only one of them.

const TUNNEL = "del_tunnel";

export const tunnel: JobFixture = {
  detail: job({
    id: "job_tunnel",
    title: "What the Skarsund tunnel costs now",
    request: "One page for the county council on Tuesday: what does the Skarsund tunnel cost now, when does it open and how long will drivers pay toll? The members have read different numbers in the paper. Where sources differ, say so and say why.",
    status: "partial",
    created_at: at("09:00"),
    updated_at: at("09:00:06"),
    spend: spend("1.49", "0", "12.00"),
    outcome: {
      status: "partial",
      headline: "“Where sources differ, it says so and says why.” is not met: the note explains that the two cost estimates differ in price level and in the risk allowance, which partly satisfies the requirement, but it presents the autumn of 2031 as the date of opening without any indication that a different date…, and 2 more things are open.",
      summary: "Delivered: skarsund-note.md (version 1). 4 of 7 checks passed.",
      gaps: [
        {
          text: "“Where sources differ, it says so and says why.” is not met: the note explains that the two cost estimates differ in price level and in the risk allowance, which partly satisfies the requirement, but it presents the autumn of 2031 as the date of opening without any indication that a different date…",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 5, “Where sources differ, it says so and says why.”, is not met. The note explains that the two cost estimates differ in price level and in the risk allowance, which partly satisfies the requirement, but it presents the autumn of 2031 as the date of opening without any indication that a different date has been reported, and it does not mention the figure of NOK 4.9 billion that members may also have read. Whether the latter counts as a difference between sources or merely as a different quantity is debatable.",
          clause_id: "cl_5",
          check_id: "ck_tunnel5",
          also: [],
          resolution: "this is put right: State that a later opening has been reported, by whom and when, and explain in one sentence why signed contracts of NOK 4.9 billion are not the cost of the tunnel.",
        },
        {
          text: "The source gives another figure or date than this: “In 2023 the ministry expected 20 years”.",
          to_do: "Tell Dobby to correct it, or accept it as it is.",
          finding: "“Cited figures match” in Note for the council did not pass. Statement 6, “In 2023 the ministry expected 20 years”: Date differs: the claim has 2023, the passage does not mention it.",
          clause_id: null,
          check_id: "ck_tunnel6",
          also: [],
          resolution: "each cited figure is the one its source gives",
        },
        {
          text: "Sources disagree on something, and the result does not say so.",
          to_do: "Tell Dobby to give both sides, or accept it as it is.",
          finding: "“Disagreements are shown” in Note for the council did not pass. The text does not say that sources disagree: “Skarsund crossing: decision document” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
          clause_id: null,
          check_id: "ck_tunnel7",
          also: [],
          resolution: "the text gives both sides and says what that means for the conclusion",
        },
      ],
      disclosures: [],
      said: "The note fits on one page. There are several figures for the cost in circulation and I have recorded the disagreement. I used the Audit Office because it is the latest full estimate. For the opening I used the company's annual report as the primary source and not the newspaper, because the newspaper quotes the company only indirectly and the new schedule has not been presented yet. You may want to call the project office before Tuesday to ask which date they will confirm. The toll period is the Audit Office's as well.",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      guesses: [],
      sent: [],
      digest: nothingToDigest,
      decided_at: at("09:00:06"),
    },
    brief: {
      version: 1,
      purpose: "A note for the council meeting on 5 January 2027.",
      audience: "Members of the county council",
      success: "Nobody is surprised by another figure in the meeting.",
      clauses: [
        clause(1, "It fits on one page.", { words: "One page for the county council on Tuesday" }),
        clause(2, "It says what the tunnel costs now.", { words: "what does the Skarsund tunnel cost now" }),
        clause(3, "It says when the tunnel opens.", { words: "when does it open" }),
        clause(4, "It says how long drivers will pay toll.", { words: "how long will drivers pay toll?" }),
        clause(5, "Where sources differ, it says so and says why.", { words: "Where sources differ, say so and say why." }),
      ],
    },
    checks: [
      check("tunnel1", 1, "Requirement 1", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# The Skarsund tunnel: cost, opening and toll", deliverable_id: null, version: null, page: null }],
      }),
      check("tunnel2", 2, "Requirement 2", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# The Skarsund tunnel: cost, opening and toll", deliverable_id: null, version: null, page: null }],
      }),
      check("tunnel3", 3, "Requirement 3", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# The Skarsund tunnel: cost, opening and toll", deliverable_id: null, version: null, page: null }],
      }),
      check("tunnel4", 4, "Requirement 4", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# The Skarsund tunnel: cost, opening and toll", deliverable_id: null, version: null, page: null }],
      }),
      check("tunnel5", 5, "Requirement 5", "failed", {
        method: "review",
        version: 1,
        summary: "The note explains that the two cost estimates differ in price level and in the risk allowance, which partly satisfies the requirement, but it presents the autumn of 2031 as the date of opening without any indication that a different date has been reported, and it does not mention the figure of NOK 4.9 billion that members may also have read. Whether the latter counts as a difference between sources or merely as a different quantity is debatable.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "The tunnel is planned to open in the autumn of 2031", deliverable_id: null, version: null, page: null }],
      }),
      check("tunnel6", null, "Cited figures match", "failed", {
        deliverable_id: TUNNEL,
        version: 1,
        summary: "Statement 6, “In 2023 the ministry expected 20 years”: Date differs: the claim has 2023, the passage does not mention it.",
        proofs: [
          {
            label: "Differences",
            kind: "text",
            content: "Statement 6, “In 2023 the ministry expected 20 years”: Date differs: the claim has 2023, the passage does not mention it.",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("tunnel7", null, "Disagreements are shown", "failed", {
        deliverable_id: TUNNEL,
        version: 1,
        summary: "The text does not say that sources disagree: “Skarsund crossing: decision document” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
        proofs: [
          {
            label: "“Skarsund crossing: decision document” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
            kind: "table",
            content: `The tunnel is planned to open in the autumn of 2031.	Skarsund Tunnel Company: annual report 2025, Skarsund Tunnel Company, 2026-03-20
The tunnel is planned to open in 2030, before the autumn traffic begins.	The decision document names 2030 as the year of opening, which is another year than the claim gives.`,
            deliverable_id: null,
            version: null,
            page: null,
          },
          {
            label: "“Skarsund Tunnel Company: annual report 2025” limits this statement: The expected final cost is NOK 5.6 billion at 2024 prices (part of: “The expected final cost is NOK 5.6 billion at 2024 prices.”)",
            kind: "table",
            content: `the expected final cost is NOK 5.6 billion at 2024 prices, including the risk allowance	Cost control in large road projects, National Audit Office, 2025-11-04
Contracts worth NOK 4.9 billion had been signed by the end of 2025.	The company reports contracts worth NOK 4.9 billion and expects to stay within the approved frame, which suggests that the expected final cost of NOK 5.6 billion may depend on a definition that the claim does not mention.`,
            deliverable_id: null,
            version: null,
            page: null,
          },
          {
            label: "“Tunnel opening slips again” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
            kind: "table",
            content: `The tunnel is planned to open in the autumn of 2031.	Skarsund Tunnel Company: annual report 2025, Skarsund Tunnel Company, 2026-03-20
The company now says that the tunnel will open to traffic in the first half of 2032	The newspaper reports, seven months after the annual report, that the company itself has moved the opening from the autumn of 2031 to the first half of 2032.`,
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
    ],
    deliverables: [deliverable(TUNNEL, "document", "Note for the council", "skarsund-note.md", [version(1, "09:00:05", { page_count: 1 })])],
    sources: [
      source(1, "Skarsund crossing: decision document", { publisher: "Ministry of Transport", published_at: at("2023-05-12 00:00"), url: "https://ministry.example/skarsund-decision", size_chars: 259 }),
      source(2, "Cost control in large road projects", { publisher: "National Audit Office", published_at: at("2025-11-04 00:00"), url: "https://audit.example/road-projects-2025", size_chars: 432 }),
      source(3, "Skarsund Tunnel Company: annual report 2025", { publisher: "Skarsund Tunnel Company", published_at: at("2026-03-20 00:00"), url: "https://skarsundtunnel.example/annual-report-2025", size_chars: 302 }),
      source(4, "Tunnel opening slips again", { publisher: "Skarsund Dagblad", published_at: at("2026-10-08 00:00"), url: "https://skarsunddagblad.example/tunnel-opening", size_chars: 425 }),
    ],
    claims: [
      claim(1, "The expected final cost is NOK 5.6 billion at 2024 prices", [
        passage(2, "the expected final cost is NOK 5.6 billion at 2024 prices, including the risk allowance", {
          start: 61,
          end: 148,
          before: "Cost control in large road projects\n\nFor the Skarsund tunnel ",
          after: ". The increase since the decision document has two causes: general price growth of about 17 percent, and changes to the rock support and the ventilation.",
        }),
      ], { deliverable_ids: [TUNNEL] }),
      claim(2, "When the council last dealt with the tunnel the estimate was NOK 4.1 billion at 2021 prices", [
        passage(1, "The investment is estimated at NOK 4.1 billion at 2021 prices, excluding the risk allowance.", { start: 38, end: 130, before: "Skarsund crossing: decision document\n\n", after: " Tolls repay 40 percent of the investment over 20 years." }),
      ], { deliverable_ids: [TUNNEL] }),
      claim(3, "The two figures are not at the same prices, and only the newer one includes the risk allowance, so the difference of NOK 1.5 billion is not all extra cost", [], { kind: "interpretation", inputs: [1, 2], deliverable_ids: [TUNNEL] }),
      claim(4, "The tunnel is planned to open in the autumn of 2031", [
        passage(3, "The tunnel is planned to open in the autumn of 2031.", {
          start: 250,
          end: 302,
          before: "The company expects to stay within the approved frame, and the board sees no reason to change the expected final cost at current prices. ",
        }),
      ], { deliverable_ids: [TUNNEL] }),
      claim(5, "Repayment by tolls is now expected to take 24 years", [
        passage(2, "Repayment by tolls is now expected to take 24 years.", { start: 380, end: 432, before: "The Audit Office notes that the project has not reported the two separately.\n\n" }),
      ], { deliverable_ids: [TUNNEL] }),
      claim(6, "In 2023 the ministry expected 20 years", [
        passage(1, "Tolls repay 40 percent of the investment over 20 years.", {
          start: 131,
          end: 186,
          before: "Skarsund crossing: decision document\n\nThe investment is estimated at NOK 4.1 billion at 2021 prices, excluding the risk allowance. ",
          after: " The tunnel is planned to open in 2030, before the autumn traffic begins.",
          warnings: ["Precision differs: the passage says “over”, the claim does not."],
        }),
      ], { warnings: ["Date differs: the claim has 2023, the passage does not mention it."], deliverable_ids: [TUNNEL] }),
    ],
    conflicts: [
      {
        id: "cf_tunnel1",
        summary: "Sources give three different figures for the cost of the Skarsund tunnel: NOK 4.1 billion, NOK 5.6 billion and NOK 4.9 billion.",
        effect: "The note uses the figure of the Audit Office because it is the most recent full estimate and includes the risk allowance. If the council compares it with the decision document without adjusting for price level and scope, the increase will look larger than it is; if it compares with signed contracts, the project may look cheaper than it will be.",
        claim_ids: ["cm_1", "cm_2"],
        source_ids: ["src_1", "src_2", "src_3"],
        positions: [
          {
            value: "The investment is estimated at NOK 4.1 billion at 2021 prices, excluding the risk allowance.",
            source_id: "src_1",
            deliverable_id: null,
            note: "Decision document, May 2023. 2021 prices. Without the risk allowance.",
          },
          {
            value: "The expected final cost is NOK 5.6 billion at 2024 prices, including the risk allowance.",
            source_id: "src_2",
            deliverable_id: null,
            note: "Audit report, November 2025. 2024 prices. With the risk allowance.",
          },
          {
            value: "Contracts worth NOK 4.9 billion had been signed by the end of 2025.",
            source_id: "src_3",
            deliverable_id: null,
            note: "Annual report of the company, March 2026. Signed contracts only, price level not stated.",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
      {
        id: "cf_tunnel2",
        summary: "“Skarsund crossing: decision document” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
        effect: "",
        claim_ids: ["cm_4"],
        source_ids: ["src_3", "src_1"],
        positions: [
          {
            value: "The tunnel is planned to open in the autumn of 2031.",
            source_id: "src_3",
            deliverable_id: null,
            note: "Skarsund Tunnel Company: annual report 2025, Skarsund Tunnel Company, 2026-03-20",
          },
          {
            value: "The tunnel is planned to open in 2030, before the autumn traffic begins.",
            source_id: "src_1",
            deliverable_id: null,
            note: "The decision document names 2030 as the year of opening, which is another year than the claim gives.",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
      {
        id: "cf_tunnel3",
        summary: "“Skarsund Tunnel Company: annual report 2025” limits this statement: The expected final cost is NOK 5.6 billion at 2024 prices (part of: “The expected final cost is NOK 5.6 billion at 2024 prices.”)",
        effect: "",
        claim_ids: ["cm_1"],
        source_ids: ["src_2", "src_3"],
        positions: [
          {
            value: "the expected final cost is NOK 5.6 billion at 2024 prices, including the risk allowance",
            source_id: "src_2",
            deliverable_id: null,
            note: "Cost control in large road projects, National Audit Office, 2025-11-04",
          },
          {
            value: "Contracts worth NOK 4.9 billion had been signed by the end of 2025.",
            source_id: "src_3",
            deliverable_id: null,
            note: "The company reports contracts worth NOK 4.9 billion and expects to stay within the approved frame, which suggests that the expected final cost of NOK 5.6 billion may depend on a definition that the claim does not mention.",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
      {
        id: "cf_tunnel4",
        summary: "“Tunnel opening slips again” contradicts this statement: The tunnel is planned to open in the autumn of 2031 (part of: “The tunnel is planned to open in the autumn of 2031.”)",
        effect: "",
        claim_ids: ["cm_4"],
        source_ids: ["src_3", "src_4"],
        positions: [
          {
            value: "The tunnel is planned to open in the autumn of 2031.",
            source_id: "src_3",
            deliverable_id: null,
            note: "Skarsund Tunnel Company: annual report 2025, Skarsund Tunnel Company, 2026-03-20",
          },
          {
            value: "The company now says that the tunnel will open to traffic in the first half of 2032",
            source_id: "src_4",
            deliverable_id: null,
            note: "The newspaper reports, seven months after the annual report, that the company itself has moved the opening from the autumn of 2031 to the first half of 2032.",
          },
        ],
        resolved: false,
        resolution: "",
        settled_by: "",
      },
    ],
  }),
  contents: [
    content(TUNNEL, 1, `# The Skarsund tunnel: cost, opening and toll

**In short:** the tunnel is now expected to cost NOK 5.6 billion, to open in the autumn of 2031, and drivers will pay toll for 24 years.

## What it costs

The expected final cost is NOK 5.6 billion at 2024 prices[^c1]. When the council last dealt with the tunnel the estimate was NOK 4.1 billion at 2021 prices[^c2]. The two figures are not at the same prices, and only the newer one includes the risk allowance, so the difference of NOK 1.5 billion is not all extra cost[^c3].

## When it opens

The tunnel is planned to open in the autumn of 2031[^c4].

## How long drivers pay toll

Repayment by tolls is now expected to take 24 years[^c5]. In 2023 the ministry expected 20 years[^c6].
`),
  ],
  sourceTexts: {
    src_1: "Skarsund crossing: decision document\n\nThe investment is estimated at NOK 4.1 billion at 2021 prices, excluding the risk allowance. Tolls repay 40 percent of the investment over 20 years. The tunnel is planned to open in 2030, before the autumn traffic begins.",
    src_2: `Cost control in large road projects

For the Skarsund tunnel the expected final cost is NOK 5.6 billion at 2024 prices, including the risk allowance. The increase since the decision document has two causes: general price growth of about 17 percent, and changes to the rock support and the ventilation. The Audit Office notes that the project has not reported the two separately.

Repayment by tolls is now expected to take 24 years.`,
    src_3: "Skarsund Tunnel Company: annual report 2025\n\nContracts worth NOK 4.9 billion had been signed by the end of 2025. The company expects to stay within the approved frame, and the board sees no reason to change the expected final cost at current prices. The tunnel is planned to open in the autumn of 2031.",
    src_4: `Tunnel opening slips again

The company now says that the tunnel will open to traffic in the first half of 2032, after water was found in the northern section in August. The project director told the paper that a new schedule would be presented to the owners before the end of the year.

In its annual report from March the company had planned to open the tunnel in the autumn of 2031. The opening was first planned for 2030.`,
  },
};
