import {
  ME,
  check,
  claim,
  clause,
  command,
  content,
  deliverable,
  file,
  job,
  limits,
  nothingToDigest,
  passage,
  question,
  quoted,
  source,
  spend,
  strand,
  version,
} from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// A board paper and its workbook, half written. One check has failed, one assumption matters, one
// claim is overstated and one is still being judged.

const yours = "The choice also settles how much of the yard we lose, which drivers have asked about since the summer.";

const paper = `# Charging at Ferrow Lane depot

Calder Valley Buses. Paper for the board, 14 January 2027. From Mara Lindqvist, Head of Fleet.

## 1. What the board is asked to decide

Which charging system to install at Ferrow Lane for the 42 electric buses on order[^c1], and whether to accept the grid connection offer before it lapses on 29 January 2027[^c4].

${yours}

## 2. The three options

| | A. Overnight | B. Managed overnight | C. Fast chargers |
|---|--:|--:|--:|
| Connection needed | 2,520 kW | 1,200 kW | 2,040 kW |
| Capital cost | £3.63m | £2.79m | £3.40m |
| Running cost a year | £0.62m | £0.46m | £0.65m |
| **Cost over ten years** | **£9.78m** | **£7.42m** | **£9.88m** |

Option B costs £2.35m less over ten years than option A[^c2], the next cheapest. It uses the same chargers, and software shares out the power so that the depot never draws more than 1,200 kW. A depot of similar size kept its peak 40% lower this way[^c3].

## 3. When each connection could be live

Pennard Networks has offered 1,200 kW from the existing substation, live by 28 February 2028[^c4], if we accept by 29 January. That is a week before the first 14 buses arrive on 6 March 2028[^c5].

Options A and C need more than the substation can give. They would wait for a new transformer at Marsh Road, planned for 2028/29[^c6] and still without planning consent. The first buses would arrive to a depot that could not charge them[^c7].
`;

const earlier = paper
  .replace("A depot of similar size kept its peak 40% lower this way[^c3].", "")
  .replace(" and still without planning consent", "");

const drafting = `## 4. Recommendation

We recommend option B. It is the cheapest over ten years and the only one that can be live before the first buses. The recommendation would change if buses had less than about 8 hours 20 minutes to charge in winter, because`;

const rows: (string | null)[][] = [
  [null, "Option A", "Option B", "Option C"],
  ["Energy a year, kWh", "2,927,400", "2,927,400", "2,927,400"],
  ["Price, pence a kWh", "17.4", "14.1", "19.2"],
  ["Connection, kW", "2,520", "1,200", "2,040"],
  ["Capacity charge, £ a kW", "42", "42", "42"],
  [null, null, null, null],
  ["Energy cost, £ a year", "509,368", "412,763", "562,061"],
  ["Capacity cost, £ a year", "105,840", "50,400", "85,680"],
  ["Running cost, £ a year", "615,208", "463,163", "647,741"],
  ["Capital cost, £", "3,626,000", "2,792,000", "3,402,000"],
  ["Cost over ten years, £", "9,778,076", "7,423,634", "9,879,408"],
];

const formulas: Record<string, string> = {
  B7: "=B2*B3/100", C7: "=C2*C3/100",
  B8: "=B4*B5", C8: "=C4*C5", D8: "=D4*D5",
  B9: "=B7+B8", C9: "=C7+C8", D9: "=D7+D8",
  B10: "=Capital!B9", C10: "=Capital!C9", D10: "=Capital!D9",
  B11: "=B10+10*B9", C11: "=C10+10*C9", D11: "=D10+10*D9",
};

const capital: (string | null)[][] = [
  [null, "Option A", "Option B", "Option C"],
  ["Chargers, number", "42", "42", "12"],
  ["Each charger, £", "38,000", "38,000", "142,000"],
  ["Chargers, £", "1,596,000", "1,596,000", "1,704,000"],
  ["Software, £", "0", "96,000", "0"],
  ["Civil works, £", "980,000", "820,000", "760,000"],
  ["Connection, £", "1,050,000", "280,000", "938,000"],
  [null, null, null, null],
  ["Capital cost, £", "3,626,000", "2,792,000", "3,402,000"],
];

const workbook = { media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" };

const offerText = `Pennard Networks
Connection offer FL-2291, 18 December 2026

This offer replaces our letter of 2 November 2026.

1. We can make 1,200 kW available from the existing Ferrow Lane substation, with energisation no later than 28 February 2028, subject to your acceptance by 29 January 2027.
2. The connection charge is £280,000 excluding VAT.
3. A larger supply would need the replacement transformer at Marsh Road.`;

const detail = job({
  id: "job_depot",
  title: "Depot charging options for the January board",
  request:
    "Compare three ways to charge 42 buses at Ferrow Lane: overnight, managed overnight, and fast chargers.\nShow capital and ten-year cost for each, from one linked workbook.\nState when each grid connection could be live, against the first buses in March 2028.\nRecommend one, and say what would change the recommendation.\nFour pages at most, in the board’s format.",
  status: "running",
  activity: "Writing section 4. An assistant is repairing the workbook.",
  spend: spend("5.84", "0.92", "12.00", {
    by_purpose: { triage: "0.03", work: "3.61", delegated: "1.18", review: "0.71", retry: "0.31" },
    unknown_calls: 1,
  }),
  created_at: at("08:52"),
  brief: {
    version: 3,
    purpose: "So the board can choose a charging system on 14 January.",
    audience: "The board of Calder Valley Buses",
    success: "The board can decide from the paper alone, and every figure can be traced.",
    clauses: [
      clause(1, "Compare three ways to charge 42 buses at Ferrow Lane: overnight, managed overnight, and fast chargers.", {
        deliverable_ids: ["del_paper"],
        how_checked: "Each option has the same measures, and each claim is judged against its passage.",
      }),
      clause(2, "Show capital and ten-year cost for each, from one linked workbook.", {
        deliverable_ids: ["del_paper", "del_workbook"],
        how_checked: "Totals are recalculated, and inputs are changed in a copy.",
      }),
      clause(3, "State when each grid connection could be live, against the first buses in March 2028.", {
        deliverable_ids: ["del_paper"],
        how_checked: "Every date has a passage that supports it.",
      }),
      clause(4, "Recommend one, and say what would change the recommendation.", { deliverable_ids: ["del_paper"] }),
      clause(5, "Buses can charge for 9 hours, 21:30 to 06:30.", {
        origin: "assumed",
        how_checked: "Winter demand is compared with the connection.",
      }),
      clause(6, "Costs are in 2026 prices, before VAT, not discounted.", { origin: "assumed" }),
      clause(7, "Four pages at most, in the board’s format.", { deliverable_ids: ["del_paper"] }),
      clause(8, "Write money as £2.79m, not £2,790,000.", { origin: "kept", required: false, kept_by: ME }),
    ],
  },
  limits: limits(
    { budget_usd: "12.00", deadline_at: "2027-01-07T12:00:00Z", working_minutes: 180, as_of: at("23:59") },
    [{ field: "deadline_at", layer: "job", clause_id: null }],
  ),
  questions: [
    question(1, "Is the charging window 9 hours, 21:30 to 06:30?", {
      id: "qu_window",
      why: "Taken from the summer rota. At 7.5 hours, option B would need 1,332 kW and its connection gives 1,200.",
      options: ["No, it is shorter in winter"],
      assumption: "9 hours, 21:30 to 06:30",
      clause_id: "cl_5",
      asked_at: at("09:14"),
    }),
  ],
  deliverables: [
    deliverable(
      "del_paper",
      "document",
      "Board paper",
      "charging-options.md",
      [
        version(4, "09:52", { author: ME, note: "Added a sentence about the yard" }),
        version(5, "10:04", { note: "Section 3 written", page_count: 2 }),
        version(6, "10:31", { note: "Trial result and planning consent added", page_count: 3 }),
      ],
      { locked: [{ id: "lock_yard", text: yours, reason: "You wrote it", removed: false }] },
    ),
    deliverable(
      "del_workbook",
      "spreadsheet",
      "Workbook",
      "charging-costs.xlsx",
      [version(3, "10:20", { note: "Ten-year costs" }), version(4, "10:33", { note: "Capacity charge corrected", page_count: 2 })],
      { stale_reason: null },
    ),
  ],
  sources: [
    source(1, "Vehicle delivery schedule", { kind: "file", file_id: "file_deliveries", private: true, retrieved_at: at("08:58") }),
    source(2, "Tollgate depot charging trial", {
      publisher: "Metro Transit Lab",
      published_at: "2026-05-12T00:00:00Z",
      url: "https://transitlab.example/tollgate-trial",
      size_chars: 61_200,
    }),
    source(3, "Connection offer FL-2291", {
      kind: "file",
      file_id: "file_offer",
      publisher: "Pennard Networks",
      published_at: "2026-12-18T00:00:00Z",
      private: true,
      size_chars: offerText.length,
    }),
    source(4, "Network development statement", {
      publisher: "Pennard Networks",
      published_at: "2026-11-04T00:00:00Z",
      version: "November 2026",
      url: "https://pennard.example/development-statement",
    }),
    source(5, "Connection offer FL-2291, first letter", {
      kind: "file",
      file_id: "file_old_offer",
      publisher: "Pennard Networks",
      published_at: "2026-11-02T00:00:00Z",
      private: true,
    }),
  ],
  claims: [
    claim(1, "42 electric buses are on order", [
      passage(1, "42", { before: "Total vehicles ordered ", locator: "Sheet Deliveries, row 11" }),
    ]),
    claim(2, "Option B costs £2.35m less over ten years than option A", [], {
      kind: "calculation",
      working: "9,778,076 − 7,423,634 = 2,354,442",
      inputs: [8, 9],
      deliverable_ids: ["del_paper", "del_workbook"],
    }),
    claim(3, "A depot of similar size kept its peak 40% lower this way", [
      passage(2, "peak demand fell by up to 40%", {
        before: "In the six trial weeks ",
        after: " against the unmanaged baseline.",
        locator: "Page 17",
        support: "overstated",
        support_note: "The source says “up to 40%”, in a trial. Sent back to be reworded.",
        warnings: ["“up to” is missing from the claim"],
      }),
    ]),
    claim(4, "Pennard Networks has offered 1,200 kW from the existing substation, live by 28 February 2028", [
      passage(
        3,
        "1,200 kW available from the existing Ferrow Lane substation, with energisation no later than 28 February 2028",
        {
          before: "We can make ",
          after: ", subject to your acceptance by 29 January 2027.",
          locator: "Page 2",
          start: offerText.indexOf("1,200 kW available"),
          end: offerText.indexOf(", subject to your"),
        },
      ),
      passage(5, "capacity of 1,200 kW", {
        before: "We expect ",
        after: " in the second quarter of 2028.",
        locator: "Page 1",
        support: "partial",
        support_note: "Gives the power but an earlier, looser date. The offer of 18 December replaces it.",
      }),
    ]),
    claim(5, "The first 14 buses arrive on 6 March 2028", [
      passage(1, "14 vehicles, week commencing 6 March 2028", { before: "Batch 1, ", locator: "Sheet Deliveries, row 6" }),
    ]),
    claim(6, "A new transformer at Marsh Road is planned for 2028/29", [
      passage(4, "replacement transformer programmed 2028/29, subject to planning consent", {
        before: "Marsh Road primary: ",
        locator: "Table 3.4",
        support: "not_judged",
        reviewer: "",
      }),
    ]),
    claim(7, "The first buses would arrive to a depot that could not charge them", [], {
      kind: "interpretation",
      inputs: [5, 6],
    }),
    claim(8, "Option A costs £9,778,076 over ten years", [], { kind: "calculation", working: "3,626,000 + 10 × 615,208" }),
    claim(9, "Option B costs £7,423,634 over ten years", [], { kind: "calculation", working: "2,792,000 + 10 × 463,163" }),
  ],
  conflicts: [
    {
      id: "cf_offer",
      summary: "Two letters from Pennard Networks give different dates for the connection",
      effect: "The later letter was used. With the earlier one, option B could miss the first buses.",
      claim_ids: ["cm_4"],
      source_ids: ["src_3", "src_5"],
      positions: [
        { value: "No later than 28 February 2028", source_id: "src_3", deliverable_id: null, note: "18 December 2026, an offer" },
        { value: "Second quarter of 2028", source_id: "src_5", deliverable_id: null, note: "2 November 2026, an estimate" },
      ],
      resolved: true,
      resolution: "The offer of 18 December says that it replaces the letter of 2 November.",
      settled_by: "agent",
    },
  ],
  facts: [
    { id: "fact_b10", key: "Ten-year cost, option B", value: "7,423,634", unit: "£", claim_id: "cm_9", deliverable_ids: ["del_paper", "del_workbook"], changed_at: at("10:20") },
    { id: "fact_c10", key: "Ten-year cost, option C", value: "9,879,408", unit: "£", claim_id: null, deliverable_ids: ["del_paper", "del_workbook"], changed_at: at("10:33") },
  ],
  checks: [
    check("same", 1, "All three are measured the same way", "passed", {
      method: "review",
      reviewer: "gw_house/quarry-2",
      proofs: [quoted("Option B costs £2.35m less over ten years than option A", "del_paper", 6)],
    }),
    check("options", 1, "Claims about each option are supported", "running", { method: "review", summary: "5 of 7 judged" }),
    check("totals", 2, "Totals recalculated independently", "passed", { deliverable_id: "del_workbook", version: 4 }),
    check("inputs", 2, "Changing the price does not change option C", "failed", {
      deliverable_id: "del_workbook",
      version: 4,
      summary: "Running costs, cell D7 holds a typed number, not a formula. Being repaired; first attempt of two.",
      proofs: [
        {
          label: "In a copy of the workbook, each price in row 3 was raised by 10%",
          kind: "table",
          content: "| | Expected change | Actual change |\n|---|--:|--:|\n| B7 | 50,937 | 50,937 |\n| C7 | 41,276 | 41,276 |\n| D7 | 56,206 | 0 |",
          deliverable_id: "del_workbook",
          version: 4,
          page: 1,
        },
      ],
    }),
    check("agree", 2, "23 shared figures agree in both files", "not_run"),
    check("dates", 3, "Every date has a passage behind it", "passed", {
      deliverable_id: "del_paper",
      version: 6,
      proofs: [quoted("Pennard Networks has offered 1,200 kW from the existing substation, live by 28 February 2028", "del_paper", 6)],
    }),
    check("dates_support", 3, "Each passage supports its date", "running", { method: "review", summary: "2 of 3 judged" }),
    check("same_view", 4, "An independent reviewer reaches the same view from the evidence", "not_run", { method: "review" }),
    check("window", 5, "Winter demand fits the connection at 9 hours", "passed"),
    check("basis", 6, "Stated in the paper and in the workbook", "passed"),
    check("pages", 7, "Three pages so far", "passed", { deliverable_id: "del_paper", version: 6 }),
    check("looked", 7, "Every finished page has been looked at", "not_run", { method: "review" }),
  ],
  milestones: [
    { id: "ms_costs", text: "Ten-year costs are worked out: managed overnight charging is lowest at £7.42m.", at: at("10:21") },
  ],
  decisions: [
    {
      id: "dc_offer",
      text: "Dobby used the 18 December connection offer, which replaces the one from 2 November.",
      rationale: "The later letter says that it replaces the earlier one.",
      by: "agent",
      at: at("09:48"),
    },
  ],
  strands: [
    strand("st_lead", "Board paper", { steps: 46, spent_usd: "4.35", activity: "Writing section 4" }),
    strand("st_repair", "Workbook repair", {
      role: "assistant",
      assignment: "Make cell D7 of Running costs follow from the price. Then check every other input cell the same way, and report the cells.",
      steps: 6,
      spent_usd: "1.18",
      activity: "Replacing the typed number in D7",
    }),
  ],
  commands: [command("cmd_yard", "Say “drivers have asked about since the summer”, it matters to them.", { deliverable_id: "del_paper" })],
  files: [
    file("file_deliveries", "Vehicle delivery schedule.csv"),
    file("file_offer", "Connection offer FL-2291.pdf"),
    file("file_old_offer", "Pennard letter 2 November.pdf"),
    file("file_scan", "Yard plan 1998.pdf", { readable: false, note: "A scan without text. Dobby cannot read it." }),
  ],
  time: {
    working_seconds: 6_480,
    waiting_seconds: 0,
    working_limit_seconds: 10_800,
    deadline_at: "2027-01-07T12:00:00Z",
    unlikely_to_fit: null,
    round_working_seconds: 6_480,
  },
  if_stopped_now: {
    status: "partial",
    headline: "The comparison and dates are ready; the recommendation is not written.",
    summary: "",
    gaps: [
      { text: "Changing the price does not change option C.", to_do: "", finding: "", clause_id: "cl_2", check_id: "ck_inputs", also: [], resolution: "Closes when cell D7 is a formula and the check passes." },
      { text: "Two of seven claims are not judged yet, and one was sent back.", to_do: "", finding: "", clause_id: "cl_1", check_id: "ck_options", also: [], resolution: "Closes when the reviewer has judged them." },
      { text: "One date is still to be judged against its passage.", to_do: "", finding: "", clause_id: "cl_3", check_id: "ck_dates_support", also: [], resolution: "Closes when the reviewer has judged it." },
      { text: "There is no recommendation.", to_do: "", finding: "", clause_id: "cl_4", check_id: "ck_same_view", also: [], resolution: "Closes when section 4 is written and reviewed." },
      { text: "The finished pages have not been looked at.", to_do: "", finding: "", clause_id: "cl_7", check_id: "ck_looked", also: [], resolution: "Closes when the paper is complete." },
    ],
    disclosures: ["One model call has no reported cost."],
    said: "",
    shown: [],
    not_tried: [],
    usual: [],
    ended_by: "handed_in",
    digest: nothingToDigest,
    guesses: [],
    sent: [],
    decided_at: at("10:38"),
  },
  kept_used: [{ id: "ke_copy", text: "Change every input of a workbook in a copy before calling it done.", by: "" }],
});

export const depot: JobFixture = {
  detail,
  contents: [
    content("del_paper", 4, earlier.split("## 3.")[0]!),
    content("del_paper", 5, earlier),
    content("del_paper", 6, paper),
    content("del_workbook", 3, null, { ...workbook, sheet: [{ name: "Running costs", rows, formulas, truncated: false }] }),
    content("del_workbook", 4, null, {
      ...workbook,
      sheet: [
        { name: "Running costs", rows, formulas, truncated: false },
        { name: "Capital", rows: capital, formulas: { B4: "=B2*B3", C4: "=C2*C3", D4: "=D2*D3", B9: "=SUM(B4:B7)", C9: "=SUM(C4:C7)", D9: "=SUM(D4:D7)" }, truncated: false },
      ],
    }),
  ],
  sourceTexts: { src_3: offerText },
  drafting: { deliverableId: "del_paper", text: drafting },
};
