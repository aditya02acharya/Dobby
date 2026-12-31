import type { Guess } from "../../../src/api/contract.ts";
import type { JobFixture } from "../../build.ts";
import { check, claim, clause, content, deliverable, job, nothingToDigest, passage, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// A figure for cafés that nobody could find: the memo uses one from festivals.

const CUPS = "del_cups";
const guesses: Guess[] = [
  {
    ref: "line 7",
    text: "The 14 cafés together sell 5,200 drinks to take away on an ordinary day.",
    why: "It is the average of the four cafés whose figures are on your website, times fourteen. With half as many drinks the town's system would cost about DKK 800,000 less a year.",
    changes: "result",
    question_id: null,
    clause_id: "cl_7",
  },
];

export const cups: JobFixture = {
  detail: job({
    id: "job_cups",
    title: "Deposit cups for fourteen cafés",
    request: "We run 14 cafés in Havnby and want to replace throwaway cups with deposit cups by May. Write me a two-page memo: how many cups do we need, what share of them never comes back, what does the first year cost, and should we join the town's system or run our own? Use real figures from places that have done it, not estimates.",
    status: "partial",
    created_at: at("09:00"),
    updated_at: at("09:00:09"),
    spend: spend("2.34", "0", "12.00"),
    outcome: {
      status: "partial",
      headline: "“It gives the share of cups that never comes back, from places that have done it.” is not met: the memo gives a range of 8 to 14 percent and works with 11 percent, but the surrounding text indicates that this range was observed at three festivals rather than in cafés, and the memo itself says in the preceding sentence that no…, and 3 more things are open.",
      summary: "Delivered: deposit-cups.md (version 1). 5 of 9 checks passed.",
      gaps: [
        {
          text: "“It gives the share of cups that never comes back, from places that have done it.” is not met: the memo gives a range of 8 to 14 percent and works with 11 percent, but the surrounding text indicates that this range was observed at three festivals rather than in cafés, and the memo itself says in the preceding sentence that no…",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 3, “It gives the share of cups that never comes back, from places that have done it.”, is not met. The memo gives a range of 8 to 14 percent and works with 11 percent, but the surrounding text indicates that this range was observed at three festivals rather than in cafés, and the memo itself says in the preceding sentence that no published figure for cafés was found. It could be argued that a festival is a place that has done it; however, the deposit there was twice as high and visitors reportedly kept cups as souvenirs, so on balance the requirement does not appear to be satisfied for the kind of business in question.",
          clause_id: "cl_3",
          check_id: "ck_cups3",
          also: [],
          resolution: "this is put right: A share of cups that were not returned in cafés, for example from annex 4 of the Lindum evaluation, or a clear statement that the figure is unknown and what the result would be for a low and a high value.",
        },
        {
          text: "“Every figure comes from a place that has done it and not from an estimate.” is not met: Most figures are attributed to a named place, but at least one, the 11 percent used for lost cups, is described as the middle of a range and is therefore an estimate, and the 5,200 drinks a day are not attributed to anyone.",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 6, “Every figure comes from a place that has done it and not from an estimate.”, is not met. Most figures are attributed to a named place, but at least one, the 11 percent used for lost cups, is described as the middle of a range and is therefore an estimate, and the 5,200 drinks a day are not attributed to anyone.",
          clause_id: "cl_6",
          check_id: "ck_cups6",
          also: [],
          resolution: "this is put right: Replace the 11 percent and the 5,200 drinks by measured figures, or mark them as estimates that the owners have to confirm.",
        },
        {
          text: "This is not what its source says: “Between 8 and 14 percent of the cups handed out by cafés are not returned”.",
          to_do: "Tell Dobby to correct it or leave it out, or accept it.",
          finding: "“Sources support the claims” in Memo on deposit cups did not pass. 1 claim of 8 not supported. First: Statement 5, “Between 8 and 14 percent of the cups handed out by cafés are not returned”: it says more than the source. The passage is about three festivals with a deposit of DKK 10, where some visitors kept the cup as a souvenir, and it says nothing about cafés. The passage does support: “At three festivals between 8 and 14 percent of the cups were not returned.”",
          clause_id: null,
          check_id: "ck_cups8",
          also: [],
          resolution: "every claim says no more than its passages do",
        },
        {
          text: "The total for an own system rests on a loss rate of 11 percent that was observed at festivals and on Lindum's cost per cup, which already includes replacing lost cups according to common practice in such evaluations, although the memo does…",
          to_do: "Tell Dobby to correct it, or accept it as it is.",
          finding: "“Stands up to a critical reader” in Memo on deposit cups did not pass. “**DKK 7,670,520**”: The total for an own system rests on a loss rate of 11 percent that was observed at festivals and on Lindum's cost per cup, which already includes replacing lost cups according to common practice in such evaluations, although the memo does not say so. The two cost lines may therefore count the same loss twice, and a reader who compares the two columns would probably conclude that the difference is larger than the evidence can show.",
          clause_id: null,
          check_id: "ck_cups9",
          also: [],
          resolution: "this is put right: Leave out the separate line for lost cups or show what it would be at 5 and at 15 percent, and say that the recommendation does not depend on it.",
        },
      ],
      disclosures: [
        "Dobby assumed: The 14 cafés together sell 5,200 drinks to take away on an ordinary day. It is the average of the four cafés whose figures are on your website, times fourteen. With half as many drinks the town's system would cost about DKK 800,000 less a year.",
        "Not every search could be made: 1 failed (“genbrugskrus pant returprocent caféer evaluering bilag”). Where this result says that nothing was found, it may only mean that nobody could look.",
        "Not every page could be opened: 2 stayed closed (“https://www.lindum.example/files/annex-4-return-rates.pdf” and “https://circularcups.example/reports/cafe-loss-rates-2025”). Nothing on them was read.",
      ],
      said: "The memo is finished and recommends the town's system. I could not find a published figure for the share of cups that cafés lose. The Lindum evaluation says that it is in annex 4, but the annex did not open, and neither did a report by Circular Cups that seems to have loss rates for cafés. One of my searches in Danish also failed twice. I therefore used the range from three festivals and took the middle, which I say in the text. I should also mention that the 5,200 drinks a day come from the four cafés that publish their numbers, that the washing cost per cup is Lindum's and may be different…",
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
      purpose: "Deciding how to replace throwaway cups before May 2027.",
      audience: "The two owners of the cafés",
      success: "They can decide between the two systems.",
      clauses: [
        clause(1, "The memo is at most two pages long.", { words: "Write me a two-page memo" }),
        clause(2, "It says how many cups the 14 cafés need to start with.", { words: "how many cups do we need" }),
        clause(3, "It gives the share of cups that never comes back, from places that have done it.", { words: "what share of them never comes back" }),
        clause(4, "It gives the cost of the first year in kroner.", { words: "what does the first year cost" }),
        clause(5, "It says whether to join the town's system or to run an own one.", { words: "should we join the town's system or run our own?" }),
        clause(6, "Every figure comes from a place that has done it and not from an estimate.", { words: "Use real figures from places that have done it, not estimates." }),
        clause(7, "The 14 cafés together sell 5,200 drinks to take away on an ordinary day.", {
          origin: "assumed",
          changes: "result",
          why: "It is the average of the four cafés whose figures are on your website, times fourteen. With half as many drinks the town's system would cost about DKK 800,000 less a year.",
        }),
      ],
    },
    guesses,
    checks: [
      check("cups1", 1, "Requirement 1", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Deposit cups for our fourteen cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups2", 2, "Requirement 2", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Deposit cups for our fourteen cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups3", 3, "Requirement 3", "failed", {
        method: "review",
        version: 1,
        summary: "The memo gives a range of 8 to 14 percent and works with 11 percent, but the surrounding text indicates that this range was observed at three festivals rather than in cafés, and the memo itself says in the preceding sentence that no published figure for cafés was found. It could be argued that a festival is a place that has done it; however, the deposit there was twice as high and visitors reportedly kept cups as souvenirs, so on balance the requirement does not appear to be satisfied for the kind of business in question.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "We did not find a published figure for cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups4", 4, "Requirement 4", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Deposit cups for our fourteen cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups5", 5, "Requirement 5", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Deposit cups for our fourteen cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups6", 6, "Requirement 6", "failed", {
        method: "review",
        version: 1,
        summary: "Most figures are attributed to a named place, but at least one, the 11 percent used for lost cups, is described as the middle of a range and is therefore an estimate, and the 5,200 drinks a day are not attributed to anyone.",
        reviewer: REVIEWER,
        proofs: [
          {
            label: "Where",
            kind: "text",
            content: "We have used 11 percent, the middle of that range, in the figures below.",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("cups7", 7, "Requirement 7", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# Deposit cups for our fourteen cafés", deliverable_id: null, version: null, page: null }],
      }),
      check("cups8", null, "Sources support the claims", "failed", {
        method: "review",
        deliverable_id: CUPS,
        version: 1,
        summary: "1 claim of 8 not supported. First: Statement 5, “Between 8 and 14 percent of the cups handed out by cafés are not returned”: it says more than the source. The passage is about three festivals with a deposit of DKK 10, where some visitors kept the cup as a souvenir, and it says nothing about cafés. The passage does support: “At three festivals between 8 and 14 percent of the cups were not returned.”",
        reviewer: REVIEWER,
        proofs: [
          {
            label: "Claims",
            kind: "text",
            content: "Statement 5, “Between 8 and 14 percent of the cups handed out by cafés are not returned”: it says more than the source. The passage is about three festivals with a deposit of DKK 10, where some visitors kept the cup as a souvenir, and it says nothing about cafés. The passage does support: “At three festivals between 8 and 14 percent of the cups were not returned.”",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("cups9", null, "Stands up to a critical reader", "failed", {
        method: "review",
        deliverable_id: CUPS,
        version: 1,
        summary: "“**DKK 7,670,520**”: The total for an own system rests on a loss rate of 11 percent that was observed at festivals and on Lindum's cost per cup, which already includes replacing lost cups according to common practice in such evaluations, although the memo does not say so. The two cost lines may therefore count the same loss twice, and a reader who compares the two columns would probably conclude that the difference is larger than the evidence can show.",
        reviewer: REVIEWER,
        proofs: [
          {
            label: "“**DKK 7,670,520**”",
            kind: "text",
            content: "The total for an own system rests on a loss rate of 11 percent that was observed at festivals and on Lindum's cost per cup, which already includes replacing lost cups according to common practice in such evaluations, although the memo does not say so. The two cost lines may therefore count the same loss twice, and a reader who compares the two columns would probably conclude that the difference is larger than the evidence can show.\nTo put it right: Leave out the separate line for lost cups or show what it would be at 5 and at 15 percent, and say that the recommendation does not depend on it.",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
    ],
    deliverables: [deliverable(CUPS, "document", "Memo on deposit cups", "deposit-cups.md", [version(1, "09:00:08", { page_count: 2 })])],
    sources: [
      source(1, "Deposit cups in Lindum: evaluation of the first year", { publisher: "Lindum Municipality", published_at: at("2025-03-18 00:00"), url: "https://www.lindum.example/deposit-cups-evaluation", size_chars: 546 }),
      source(2, "Reusable cups in small cafés: a guide", { publisher: "Nordic Café Association", published_at: at("2024-06-04 00:00"), url: "https://nordiccafe.example/guides/reusable-cups", size_chars: 427 }),
      source(3, "Havnby starts a common deposit system for cups", { publisher: "Havnby Municipality", published_at: at("2026-09-22 00:00"), url: "https://www.havnby.example/news/deposit-system", size_chars: 411 }),
      source(4, "What three festivals learned about deposit cups", { publisher: "Fjord Events", published_at: at("2023-11-02 00:00"), url: "https://fjordevents.example/deposit-cups", size_chars: 276 }),
    ],
    claims: [
      claim(1, "A café should own three times the number of cups that it hands out on a busy day", [
        passage(2, "a café should own three times the number of cups that it hands out on a busy day", {
          start: 59,
          end: 139,
          before: "Reusable cups in small cafés: a guide\n\nAs a rule of thumb, ",
          after: ": one third in use, one third in the wash and one third in reserve. A cup of polypropylene costs between DKK 6 and DKK 9 for orders above 10,000.",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(2, "For 5,200 drinks a day that is 15,600 cups", [], {
        kind: "calculation",
        working: "5,200 × 3 = 15,600",
        inputs: [1],
        guesses: ["line 7"],
        warnings: ["Not in the inputs: the working uses 5,200, 3, which no input states."],
        deliverable_ids: [CUPS],
      }),
      claim(3, "A cup costs between DKK 6 and DKK 9 for orders above 10,000", [
        passage(2, "A cup of polypropylene costs between DKK 6 and DKK 9 for orders above 10,000.", {
          start: 207,
          end: 284,
          before: "As a rule of thumb, a café should own three times the number of cups that it hands out on a busy day: one third in use, one third in the wash and one third in reserve. ",
          after: "\n\nCafés that share a scheme report fewer cups in reserve.",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(4, "We did not find a published figure for cafés", [], { kind: "unknown", deliverable_ids: [CUPS] }),
      claim(5, "Between 8 and 14 percent of the cups handed out by cafés are not returned", [
        passage(4, "At the three festivals between 8 and 14 percent of the cups were not returned.", {
          start: 49,
          end: 127,
          before: "What three festivals learned about deposit cups\n\n",
          after: " Visitors paid a deposit of DKK 10 and could return cups at every bar.",
          support: "overstated",
          support_note: "The passage is about three festivals with a deposit of DKK 10, where some visitors kept the cup as a souvenir, and it says nothing about cafés. The passage does support: “At three festivals between 8 and 14 percent of the cups were not returned.”",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(6, "The town charges cafés DKK 0.85 for every cup that they hand out", [
        passage(3, "Cafés pay DKK 0.85 for every cup that they hand out.", {
          start: 156,
          end: 208,
          before: "Havnby starts a common deposit system for cups\n\nFrom 1 May 2027 customers can return deposit cups at twelve machines in the town centre and at the station. ",
          after: " The price covers washing, transport and cups that are lost. The deposit is DKK 5.\n\nCafés that want to take part from the first day sign up by 1 February 2027.",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(7, "With 360 days a year and 5,200 cups a day that comes to DKK 1,591,200", [], {
        kind: "calculation",
        working: "360 × 5,200 = 1,872,000. 1,872,000 × 0.85 = 1,591,200",
        inputs: [6],
        guesses: ["line 7"],
        warnings: ["Not in the inputs: the working uses 360, 5,200, which no input states."],
        deliverable_ids: [CUPS],
      }),
      claim(8, "Lindum spent DKK 3.9 million on 1,214,000 cups in its first year", [
        passage(1, "In the first year 1,214,000 cups were handed out at 46 points of sale. The running cost of the scheme was DKK 3.9 million in 2024", {
          start: 54,
          end: 183,
          before: "Deposit cups in Lindum: evaluation of the first year\n\n",
          after: ", of which washing and transport made up 71 percent.\n\nThe return rate depended strongly on where the machines stood. It is reported for each point of sale in the technical annex (annex 4).",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(9, "That is DKK 3.21 for each cup", [], { kind: "calculation", working: "3,900,000 / 1,214,000 = 3.21", inputs: [8], deliverable_ids: [CUPS] }),
      claim(10, "Joining the town's system is about five times cheaper than running our own", [], { kind: "interpretation", inputs: [6, 9], deliverable_ids: [CUPS] }),
      claim(11, "The town's machines open on 1 May 2027", [
        passage(3, "From 1 May 2027 customers can return deposit cups at twelve machines in the town centre and at the station.", {
          start: 48,
          end: 155,
          before: "Havnby starts a common deposit system for cups\n\n",
          after: " Cafés pay DKK 0.85 for every cup that they hand out. The price covers washing, transport and cups that are lost. The deposit is DKK 5.",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(12, "The price includes washing, transport and lost cups", [
        passage(3, "The price covers washing, transport and cups that are lost.", {
          start: 209,
          end: 268,
          before: "From 1 May 2027 customers can return deposit cups at twelve machines in the town centre and at the station. Cafés pay DKK 0.85 for every cup that they hand out. ",
          after: " The deposit is DKK 5.\n\nCafés that want to take part from the first day sign up by 1 February 2027.",
        }),
      ], { deliverable_ids: [CUPS] }),
      claim(13, "Cafés that want to take part from the first day sign up by 1 February 2027", [
        passage(3, "Cafés that want to take part from the first day sign up by 1 February 2027.", {
          start: 292,
          end: 367,
          before: "Cafés pay DKK 0.85 for every cup that they hand out. The price covers washing, transport and cups that are lost. The deposit is DKK 5.\n\n",
          after: " Those who sign up later join in the autumn.",
        }),
      ], { deliverable_ids: [CUPS] }),
    ],
  }),
  contents: [
    content(CUPS, 1, `# Deposit cups for our fourteen cafés

**Recommendation:** join the town's system. It costs about DKK 1.6 million in the first year, we do not have to buy or wash cups, and lost cups are included in the price.

## How many cups we need

A café should own three times the number of cups that it hands out on a busy day[^c1]. For 5,200 drinks a day that is 15,600 cups[^c2]. A cup costs between DKK 6 and DKK 9 for orders above 10,000[^c3]. In the town's system we would not buy any.

## How many cups never come back

We did not find a published figure for cafés[^c4]. Between 8 and 14 percent of the cups handed out by cafés are not returned[^c5]. We have used 11 percent, the middle of that range, in the figures below.

## What the first year costs

| | Town's system | Our own |
|---|--:|--:|
| Cups to buy | DKK 0 | DKK 117,000 |
| Washing and transport | in the price | DKK 6,009,120 |
| Lost cups | in the price | DKK 1,544,400 |
| **First year** | **DKK 1,591,200** | **DKK 7,670,520** |

The town charges cafés DKK 0.85 for every cup that they hand out[^c6]. With 360 days a year and 5,200 cups a day that comes to DKK 1,591,200[^c7]. Lindum spent DKK 3.9 million on 1,214,000 cups in its first year[^c8]. That is DKK 3.21 for each cup[^c9], which we have applied to our own number of cups.

## Whether to join the town

Joining the town's system is about five times cheaper than running our own[^c10]. The town's machines open on 1 May 2027[^c11]. The price includes washing, transport and lost cups[^c12]. Cafés that want to take part from the first day sign up by 1 February 2027[^c13].

Six of our cafés are more than 800 metres from the nearest machine, so customers there would bring cups back to the counter.
`),
  ],
  sourceTexts: {
    src_1: `Deposit cups in Lindum: evaluation of the first year

In the first year 1,214,000 cups were handed out at 46 points of sale. The running cost of the scheme was DKK 3.9 million in 2024, of which washing and transport made up 71 percent.

The return rate depended strongly on where the machines stood. It is reported for each point of sale in the technical annex (annex 4).

Points of sale without a machine nearby asked for more cups during the summer. Staff at the smaller cafés said that taking back cups at the counter cost them time at midday.`,
    src_2: `Reusable cups in small cafés: a guide

As a rule of thumb, a café should own three times the number of cups that it hands out on a busy day: one third in use, one third in the wash and one third in reserve. A cup of polypropylene costs between DKK 6 and DKK 9 for orders above 10,000.

Cafés that share a scheme report fewer cups in reserve. The guide has no figures on losses, because its members count them in different ways.`,
    src_3: `Havnby starts a common deposit system for cups

From 1 May 2027 customers can return deposit cups at twelve machines in the town centre and at the station. Cafés pay DKK 0.85 for every cup that they hand out. The price covers washing, transport and cups that are lost. The deposit is DKK 5.

Cafés that want to take part from the first day sign up by 1 February 2027. Those who sign up later join in the autumn.`,
    src_4: "What three festivals learned about deposit cups\n\nAt the three festivals between 8 and 14 percent of the cups were not returned. Visitors paid a deposit of DKK 10 and could return cups at every bar. Many visitors kept a cup as a souvenir because it carried the festival's name.",
  },
};
