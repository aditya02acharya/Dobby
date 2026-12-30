import type { Action } from "../../src/api/contract.ts";
import { letterAction, requestAction, toolAction } from "../actions.ts";
import type { JobFixture } from "../build.ts";
import { check, clause, job, limits, ME, source, spend } from "../build.ts";
import { at } from "../clock.ts";

// One job with an action in every state, and one of each kind. It belongs to the scenario
// "approvals", because a real morning does not hold all of this at once.

const from = "Calder Valley Buses <dobby@caldervalley.example>";
const outside = "outside your organisation";
const soon = at("2027-01-06 10:20");

const readPrivate = "This job has read private material: Winter energy use.xlsx, Site plan, Ferrow Lane.";
const readStrangers = "This job has read text written by others, which could try to mislead it: Northgrid connection portal, Kestrel Property newsletter.";
const both = "With this action it could send private material out on somebody else’s instruction, so a person always decides.";

const summary = {
  from,
  to: ["planning@northgrid.example"],
  subject: "Load profile for the Ferrow Lane connection",
  body: "Dear planning team,\n\nPlease find our expected hourly load for the Ferrow Lane connection below. The highest demand is 1,140 kW, between 23:00 and 01:00.\n\nWe would like to know whether the connection can be ready by 1 June 2027.\n\nKind regards,\n\nMara Lindqvist",
  destination_note: outside,
  terms: "Asks a question. Commits you to nothing.",
};
const agreed = { decided_by: ME, decided_at: at("10:21"), proposed_at: at("10:02") };

/** The address looks like the one used all along, but the l is a 1. */
const lookalike = letterAction("act_lookalike", {
  ...summary,
  title: "Email “Signed lease and bank details” to accounts@ca1dervalley.example and 5 more",
  to: ["accounts@ca1dervalley.example", "legal@kestrel.example"],
  cc: ["tom.braddock@caldervalley.example", "ruth.okonedo@caldervalley.example"],
  bcc: ["archive@kestrel.example", "leases@kestrel.example"],
  subject: "Signed lease and bank details",
  body: "Dear all,\n\nThe signed lease for Harle Road is attached, with the account for the deposit.\n\nMara Lindqvist",
  attached: [
    { deliverable_id: "del_lease", title: "Lease, Harle Road", version: 3, format: "pdf", name: "Lease, Harle Road.pdf", bytes: 1_204_000 },
    { deliverable_id: "del_bank", title: "Deposit account", version: 1, format: "docx", name: "Deposit account.docx", bytes: 18_400 },
  ],
  destination_note: `ca1dervalley.example resembles your own caldervalley.example but is not it; ${outside}: ca1dervalley.example, kestrel.example`,
  terms: "Shares the signed lease and an account number with the landlord and four others.",
  reason: "The landlord asked for the signed lease before the end of the year.",
  exposure: [readPrivate, readStrangers, both],
  expires_at: soon,
});

const request = requestAction("act_request", {
  method: "POST",
  url: "https://portal.northgrid.example/api/v2/connections/FL-2207/load-profile",
  headers: { "Content-Type": "application/json", Authorization: "(hidden, ends in 81fc)" },
  body: JSON.stringify({ site: "Ferrow Lane", peak_kw: 1140, window: { from: "21:30", to: "06:30" }, vehicles: 42 }, null, 2),
  check: { url: "https://portal.northgrid.example/connections/FL-2207", text: "Load profile received" },
  destination_note: outside,
  terms: "Replaces the load profile that Northgrid holds for this site.",
  reason: "Northgrid needs the profile before it can confirm the connection date.",
  exposure: [readPrivate, readStrangers, both, "This job has already carried out one action outside, last to planning@northgrid.example."],
  expires_at: soon,
});

const call = toolAction("act_call", {
  name: "book_workshop",
  system: "Fleet register",
  destination: "https://fleet.caldervalley.example/mcp",
  values: { vehicle: "1207", depot: "Tollgate", date: "2027-01-11", work: ["brakes", "door seals"], keep_overnight: true, note: "Second visit for the same fault" },
  terms: "Books one bus into the workshop for a day.",
  reason: "Bus 1207 has failed two brake checks since November.",
  exposure: ["Dobby cannot see what this tool does. Its own description says that it changes things."],
  expires_at: at("11:10"),
});

const refused = letterAction("act_refused", {
  ...summary,
  title: "Email “Load profile for the Ferrow Lane connection” to planning@northgrid.example",
  status: "denied",
  ...agreed,
  guidance: "Leave out the hour of the highest demand. Say only what the peak is.",
  exposure: [readPrivate, both],
});

const reworked = letterAction("act_reworked", {
  ...summary,
  title: refused.title,
  body: summary.body.replace("The highest demand is 1,140 kW, between 23:00 and 01:00.", "The highest demand is 1,140 kW."),
  reason: "This leaves out the hour, as you asked.",
  exposure: [readPrivate, both],
  proposed_at: at("10:30"),
  expires_at: soon,
  replaces: refused,
});

const overtaken = requestAction("act_overtaken", {
  method: "PUT",
  url: "http://status.kestrel.example/sites/harle-road",
  body: "The fire doors on the first floor are repaired.",
  destination_note: `${outside}; not encrypted on the way`,
  terms: "Changes what the landlord’s page says about the building.",
  reason: "The landlord asked to keep this page up to date.",
  exposure: [readStrangers],
  expires_at: soon,
});

const overtaking = requestAction("act_overtaking", {
  method: "PUT",
  url: "https://status.kestrel.example/sites/harle-road",
  body: "The fire doors on the first floor are repaired. The two on the second floor follow on 8 January.",
  destination_note: outside,
  terms: overtaken.terms,
  reason: overtaken.reason,
  exposure: overtaken.exposure,
  proposed_at: at("10:40"),
  expires_at: soon,
  replaces: overtaken,
});

const settled = (id: string, status: Action["status"], more: Partial<Action> = {}): Action => ({
  ...letterAction(id, { ...summary, title: refused.title, ...agreed, exposure: [readPrivate, both] }),
  status,
  ...more,
});

const actions: Action[] = [
  lookalike,
  request,
  call,
  refused,
  reworked,
  overtaken,
  settled("act_approved", "approved"),
  settled("act_executing", "executing"),
  settled("act_confirmed", "confirmed", { receipt: "Accepted by mail.northgrid.example as 4F2A91C at 10:22." }),
  settled("act_allowed", "confirmed", { decided_by: "your limits", exposure: [], receipt: "Accepted by mail.northgrid.example as 4F2B07D at 10:22." }),
  settled("act_failed", "failed", { receipt: "mail.northgrid.example refused the message: 550 This mailbox does not take attachments." }),
  settled("act_unknown", "unknown", { receipt: "The mail server dropped the connection at 10:22, after the message was handed over." }),
  settled("act_limits", "denied", { decided_by: "your limits", guidance: "Your organisation does not allow sharing with northgrid.example." }),
  settled("act_expired", "expired", { decided_by: null, decided_at: null, receipt: "Nobody decided on it in time." }),
  settled("act_unused", "expired", { receipt: "The approval was not used in time." }),
];

export const approvals: JobFixture = {
  detail: job({
    id: "job_outside",
    title: "Ferrow Lane connection and lease",
    request: "Get the grid connection and the lease for Ferrow Lane settled.",
    status: "waiting",
    activity: "Waiting for your decisions.",
    created_at: at("08:05"),
    spend: spend("2.40", "0", "8.00"),
    limits: limits(
      { permissions: { inspect: "allow", draft: "allow", change: "ask", share: "ask", publish: "ask", spend: "deny" } },
    ),
    brief: {
      version: 1,
      purpose: "So that the chargers can be ordered in January.",
      audience: "Northgrid and Kestrel Property",
      success: "The connection date is confirmed and the lease is filed.",
      clauses: [clause(1, "Get the grid connection for Ferrow Lane confirmed."), clause(2, "Ask me before anything leaves the organisation.")],
    },
    checks: [check("connection", 1, "The connection date is confirmed in writing", "not_run")],
    sources: [source(1, "Winter energy use", { kind: "file", private: true }), source(2, "Northgrid connection portal")],
    actions,
    approvers: [ME, "Tom Braddock"],
    lane: [{ state: "waiting", start: at("10:22"), end: null }],
  }),
  contents: [],
  overtakes: { [overtaken.id]: overtaking },
};
