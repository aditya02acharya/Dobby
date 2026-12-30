import {
  check,
  claim,
  clause,
  content,
  deliverable,
  file,
  job,
  limits,
  ME,
  passage,
  source,
  spend,
  version,
} from "../build.ts";
import type { JobFixture } from "../build.ts";
import { letterAction } from "../actions.ts";
import { at } from "../clock.ts";

// Jobs that wait for a person: an approval that replaces an earlier one, an action nobody could
// confirm, and a limit that is nearly spent.

const letter = (date: string, extra: string) => `Dear Ms Okafor,

Thank you for your bid of 11 December for 42 depot chargers at Ferrow Lane. We have two questions before we score it.

1. You quote £38,000 for each 60 kW charger. Does that include commissioning on site?
2. Can each charger follow a limit for the whole site, set by separate management software? Our site limit would be 1,200 kW.${extra}

Please reply by ${date} 2027. This is a request for information. It does not accept your bid or commit us to a purchase.

Yours sincerely,

Mara Lindqvist
Head of Fleet, Calder Valley Buses`;

const before = letter("12 January", "");
const after = letter("15 January", " The attached schedule shows the load we expect through the night.");
const subject = "Ferrow Lane charger tender: two questions";

const ownAddress = "Calder Valley Buses <dobby@caldervalley.example>";
const schedule = { deliverable_id: "del_letter", title: "Site load schedule", version: 2, format: "pdf" };

const earlier = letterAction("act_letter_1", {
  title: "Email “Ferrow Lane charger tender: two questions” to bids@voltaro.example",
  from: ownAddress,
  to: ["bids@voltaro.example"],
  subject,
  body: before,
  status: "voided",
  destination_note: "outside your organisation",
  terms: "Asks for a reply by 12 January 2027. Does not accept the bid or commit you to buy.",
  proposed_at: at("2026-12-29 16:05"),
  decided_by: ME,
  decided_at: at("2026-12-29 16:12"),
  receipt: "A new version replaced it.",
});

const current = letterAction("act_letter_2", {
  title: earlier.title,
  from: ownAddress,
  to: ["bids@voltaro.example"],
  subject,
  body: after,
  attached: [{ ...schedule, name: "Site load schedule.pdf", bytes: 84_210 }],
  destination_note: "outside your organisation",
  terms: "Asks for a reply by 15 January 2027. Does not accept the bid or commit you to buy.",
  reason: "Two bids were scored without these answers and Voltaro’s was not, so the comparison is uneven.",
  exposure: [
    "This job has read private material: Voltaro bid, 11 December, Site load schedule.pdf.",
    "This job has read text written by others, which could try to mislead it: Voltaro bid, 11 December.",
    "With this action it could send private material out on somebody else’s instruction, so a person always decides.",
  ],
  proposed_at: at("10:36"),
  expires_at: at("2027-01-06 10:36"),
  replaces: earlier,
});

export const letters: JobFixture = {
  detail: job({
    id: "job_letters",
    title: "Questions to charger suppliers",
    request: "Ask each charger bidder what we need to know before scoring.\nOne letter each, no commitment to buy.",
    status: "waiting",
    activity: "Waiting for your decision on one letter.",
    headline: "",
    created_at: at("2026-12-29 14:20"),
    spend: spend("1.92", "0", "6.00"),
    brief: {
      version: 1,
      purpose: "So that all three bids can be scored on the same facts.",
      audience: "Three charger suppliers",
      success: "Every bidder has been asked what is missing from its bid.",
      clauses: [
        clause(1, "Ask each charger bidder what we need to know before scoring."),
        clause(2, "One letter each, with no commitment to buy."),
        clause(3, "Replies are due before scoring on 18 January.", { origin: "assumed" }),
      ],
    },
    checks: [
      check("recipient", 1, "The recipient matches the bid", "passed"),
      check("sent", 1, "The letter is confirmed as sent", "not_run"),
      check("commit", 2, "Nothing in the letter commits you to buy", "passed", { method: "review" }),
      check("due", 3, "The reply date is before scoring", "passed"),
    ],
    deliverables: [deliverable("del_letter", "process", "Letter to Voltaro", "voltaro-letter.md", [version(2, "10:35")])],
    sources: [source(1, "Voltaro bid, 11 December", { kind: "file", file_id: "file_bid", private: true })],
    claims: [],
    actions: [earlier, current],
    files: [file("file_bid", "Voltaro bid.pdf"), file("file_schedule", "Site load schedule.pdf")],
    approvers: [ME],
    lane: [
      { state: "working", start: at("2026-12-29 14:20"), end: at("2026-12-29 16:05") },
      { state: "waiting", start: at("2026-12-29 16:05"), end: at("2026-12-29 16:12") },
      { state: "working", start: at("10:22"), end: at("10:36") },
      { state: "waiting", start: at("10:36"), end: null },
    ],
  }),
  contents: [content("del_letter", 2, after)],
};

export const unconfirmed: JobFixture = {
  detail: job({
    id: "job_fire_doors",
    title: "Fire door summary for the landlord",
    request: "Send Kestrel Property the fire door summary.",
    status: "waiting",
    activity: "Waiting to hear whether an email arrived.",
    created_at: at("08:10"),
    spend: spend("0.61", "0", "3.00"),
    brief: {
      version: 1,
      purpose: "So that the landlord can book the repairs.",
      audience: "Kestrel Property",
      success: "The landlord has the summary.",
      clauses: [clause(1, "Send Kestrel Property the fire door summary.")],
    },
    checks: [check("arrived", 1, "The email is confirmed as sent", "could_not_run", { summary: "The mail server dropped the connection before it answered." })],
    actions: [
      letterAction("act_doors", {
        title: "Email “Fire door inspection summary” to repairs@kestrel.example",
        from: ownAddress,
        to: ["repairs@kestrel.example"],
        subject: "Fire door inspection summary",
        body: "The summary is attached.",
        attached: [{ deliverable_id: "del_doors", title: "Fire door summary", version: 1, format: "pdf", name: "Fire door summary.pdf", bytes: 51_300 }],
        status: "unknown",
        destination_note: "outside your organisation",
        terms: "One email with a two-page summary.",
        proposed_at: at("09:31"),
        decided_by: ME,
        decided_at: at("09:40"),
        receipt: "The mail server dropped the connection at 09:41. The message may or may not have gone, so Dobby has not sent it again.",
      }),
    ],
    lane: [{ state: "waiting", start: at("09:41"), end: null }],
  }),
  contents: [],
};

const stocktakeText = `# Stock-take, December

Seven of nine depots are reconciled. The count and the ledger differ by £4,118 in all[^c1], most of it in brake parts at Tollgate[^c2].
`;

export const stocktake: JobFixture = {
  detail: job({
    id: "job_stocktake",
    title: "Stock-take report",
    request: "Reconcile the December stock-take for all nine depots.\nExplain every difference above £250.",
    status: "waiting",
    activity: "Two of nine depots are still to be reconciled.",
    created_at: at("08:30"),
    spend: spend("7.60", "0", "8.00"),
    limits: limits({ budget_usd: "8.00", deadline_at: at("12:00") }),
    brief: {
      version: 1,
      purpose: "To close the year’s accounts.",
      audience: "Finance",
      success: "Every difference above £250 is explained.",
      clauses: [
        clause(1, "Reconcile the December stock-take for all nine depots."),
        clause(2, "Explain every difference above £250."),
      ],
    },
    checks: [
      check("depots", 1, "All nine depots are reconciled", "failed", { summary: "Seven of nine. Harle Road and Ferrow Lane are missing." }),
      check("differences", 2, "Every difference above £250 has an explanation", "running"),
    ],
    deliverables: [deliverable("del_stock", "analysis", "Stock-take report", "stock-take.md", [version(2, "10:12")])],
    sources: [source(1, "Stock ledger, December", { kind: "file", private: true })],
    claims: [
      claim(1, "The count and the ledger differ by £4,118 in all", [passage(1, "Net difference 4,118.20", { locator: "Row 212" })]),
      claim(2, "Most of the difference is in brake parts at Tollgate", [passage(1, "Tollgate, brake parts, 2,960.00", { locator: "Row 88" })]),
    ],
    lane: [
      { state: "working", start: at("08:30"), end: at("10:14") },
      { state: "waiting", start: at("10:14"), end: null },
    ],
  }),
  contents: [content("del_stock", 2, stocktakeText)],
};
