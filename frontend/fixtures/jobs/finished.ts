import { check, claim, clause, command, content, deliverable, file, job, limits, ME, nothingToDigest, passage, source, spend, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// One job for each way of ending, and one for each kind of deliverable that is not plain text.

const timetable = `# Why the winter timetable ran late

Buses ran an average of 6.4 minutes late between 1 and 23 December[^c1], against 3.1 minutes in the same weeks of 2025[^c2].

## What caused it

- **Roadworks on Canal Street** closed one lane from early December. Four routes use it[^c3].
- **Boarding took longer.** Cash payments rose after the card readers failed on 9 December[^c4].
- Snow is not a cause. No route reported snow in this period[^c5].

~~~chart
type: bar
title: Minutes late, by route
unit: minutes
source: Arrival records, 1 to 23 December[^c1]
Route, 2025, 2026
Route 2, 3.4, 9.8[^c3]
Route 5, 2.9, 8.1
Route 9, 3.3, 7.7
Route 11, 2.8, 3.2
~~~

![Two buses wait behind a digger on Canal Street](pictures/canal-street.png)

## What is not known

Route 14 has no December figures, so it is left out of every average above.
`;

export const partial: JobFixture = {
  detail: job({
    id: "job_timetable",
    title: "Why the winter timetable ran late",
    request: "Explain why buses ran late in December.\nCover all twelve routes.\nGive dates for every cause.",
    status: "partial",
    created_at: at("07:58"),
    spend: spend("2.05", "0", "8.00"),
    outcome: {
      status: "partial",
      headline: "Route 14 has no December figures. The file you supplied stops at 28 November, and 1 more thing is open.",
      summary: "Eleven of twelve routes are covered.",
      gaps: [
        { text: "Route 14 has no December figures. The file you supplied stops at 28 November.", to_do: "Add the December export, or accept it without.", finding: "", clause_id: "cl_2", check_id: "ck_routes", also: [], resolution: "Closes when you add route 14’s December export." },
        { text: "Roadworks on Canal Street are named as a cause, but no source gives their dates.", to_do: "Tell Dobby to leave it out, or accept it as it is.", finding: "", clause_id: "cl_3", check_id: "ck_causes", also: [], resolution: "Closes when the council’s permit for the works is found." },
      ],
      disclosures: ["You accepted that school routes were not compared with 2024."],
      said: "",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("09:31"),
    },
    brief: {
      version: 1,
      purpose: "For the operations meeting.",
      audience: "Operations",
      success: "Each cause has evidence and a size.",
      clauses: [
        clause(1, "Explain why buses ran late in December."),
        clause(2, "Cover all twelve routes."),
        clause(3, "Give dates for every cause."),
        clause(4, "Compare with the two years before.", { origin: "assumed" }),
      ],
    },
    checks: [
      check("explained", 1, "Each cause is supported by a passage", "passed", { method: "review" }),
      check("routes", 2, "All twelve routes are covered", "failed", { summary: "Eleven of twelve. Route 14’s file stops at 28 November.", attempts: 3 }),
      check("causes", 3, "Every cause has dates", "could_not_run", { summary: "The council’s roadworks register did not answer." }),
      check("years", 4, "Compared with 2024 and 2025", "waived", { waived_by: ME, waived_reason: "2024 is not comparable: school routes were run by another company." }),
    ],
    deliverables: [deliverable("del_late", "analysis", "Report", "winter-timetable.md", [version(2, "09:28", { page_count: 2 })])],
    sources: [
      source(1, "Arrival records, December", { kind: "file", private: true }),
      source(2, "Arrival records, 2025", { kind: "file", private: true }),
      source(3, "Driver reports, December", { kind: "file", private: true }),
    ],
    claims: [
      claim(1, "Buses ran an average of 6.4 minutes late between 1 and 23 December", [passage(1, "mean 6.4 min", { before: "All routes, 1 to 23 December: ", locator: "Row 40" })]),
      claim(2, "Buses ran 3.1 minutes late in the same weeks of 2025", [passage(2, "mean 3.1 min", { locator: "Row 38" })]),
      claim(3, "Four routes use Canal Street", [passage(3, "routes 2, 5, 9 and 14 diverted", { locator: "3 December", support: "partial", support_note: "Names the routes, but says nothing about a closed lane." })]),
      claim(4, "Cash payments rose after the card readers failed on 9 December", [passage(3, "card reader down again, taking cash", { locator: "10 December", located: "near", support: "supported" })]),
      claim(5, "No route reported snow in this period", [passage(3, "light snow, no delay", { locator: "17 December", support: "contradicted", support_note: "One report mentions snow, though without a delay." })]),
    ],
  }),
  contents: [content("del_late", 2, timetable)],
};

const answer = `Twelve months, in writing, and only on a 24 June[^c1]. The next date is **24 June 2027**, so notice for it had to arrive by 24 June 2026. The earliest you can leave now is 24 June 2028[^c2].
`;

export const lease: JobFixture = {
  detail: job({
    id: "job_lease",
    kept_used: [{ id: "ke_short", text: "Answer in one or two sentences.", by: ME }],
    suggestion: { text: "Give the next date as well as the rule.", words: "From now on tell me the next date too, not only the rule.", earlier_job_id: null, earlier_title: "" },
    title: "How much notice ends the Ferrow Lane lease?",
    request: "How much notice do we have to give to end the Ferrow Lane lease?",
    mode: "direct",
    status: "complete",
    created_at: at("09:04"),
    spend: spend("0.02", "0", "12.00"),
    outcome: { status: "complete", headline: "Twelve months, in writing, and only on a 24 June.", summary: "", gaps: [], disclosures: [], said: "", shown: [], not_tried: [], usual: [], ended_by: "handed_in", digest: nothingToDigest, guesses: [], sent: [], decided_at: at("09:06") },
    checks: [check("answered", null, "The question is answered", "passed", { method: "review" }), check("cited", null, "Each claim has a passage behind it", "passed")],
    deliverables: [deliverable("del_answer", "answer", "Answer", "answer.md", [version(1, "09:06")])],
    sources: [source(1, "Lease of Ferrow Lane depot, 2014", { kind: "file", file_id: "file_lease", private: true })],
    claims: [
      claim(1, "Notice is twelve months, in writing, and only on a 24 June", [
        passage(1, "not less than twelve months’ notice in writing expiring on 24 June in any year", { before: "The Tenant may determine this Lease by giving ", locator: "Clause 8.2, page 14" }),
      ]),
      claim(2, "The earliest you can leave now is 24 June 2028", [], { kind: "calculation", working: "Notice given after 24 June 2026 cannot expire before 24 June 2028.", inputs: [1] }),
    ],
    files: [file("file_lease", "Lease of Ferrow Lane depot.pdf")],
    time: { working_seconds: 74, waiting_seconds: 0, working_limit_seconds: 10_800, deadline_at: null, unlikely_to_fit: null, round_working_seconds: 74 },
    verdict: { correct: true, note: "", by: ME, at: at("09:12") },
  }),
  contents: [content("del_answer", 1, answer)],
};

export const slides: JobFixture = {
  detail: job({
    id: "job_slides",
    suggestion: {
      text: "Say in the notes for the speaker where each figure comes from.",
      words: "The notes do not say where 61% comes from.",
      earlier_job_id: "job_website",
      earlier_title: "Stop closure page",
    },
    title: "Ridership slides for the council",
    request: "Four slides on ridership in 2026 for the council.\nOne message to a slide.\nNotes for the speaker.",
    status: "complete",
    created_at: at("2026-12-28 13:10"),
    spend: spend("1.48", "0", "5.00"),
    outcome: { status: "complete", headline: "Four slides with notes. Ridership rose 8% and most of it came from students.", summary: "", gaps: [], disclosures: [], said: "", shown: [], not_tried: [], usual: [], ended_by: "handed_in", digest: nothingToDigest, guesses: [], sent: [], decided_at: at("2026-12-28 14:02") },
    brief: {
      version: 1,
      purpose: "For the council’s transport committee.",
      audience: "Councillors",
      success: "The committee knows what grew and why.",
      clauses: [clause(1, "Four slides on ridership in 2026."), clause(2, "One message to a slide."), clause(3, "Notes for the speaker.")],
    },
    checks: [
      check("count", 1, "There are four slides", "passed"),
      check("legible", 2, "Every slide is legible and nothing overlaps", "passed", { method: "review", deliverable_id: "del_deck", version: 2 }),
      check("notes", 3, "Every slide has notes", "passed"),
    ],
    deliverables: [deliverable("del_deck", "slides", "Slides", "ridership.pptx", [version(2, "2026-12-28 13:58", { page_count: 4 })], { formats: ["pptx", "pdf"] })],
    sources: [source(1, "Ticket sales 2025 and 2026", { kind: "file", private: true })],
    claims: [
      claim(1, "Ridership rose 8% in 2026", [passage(1, "2,410,220 to 2,603,040", { locator: "Totals" })]),
      claim(2, "Students account for 61% of the rise", [passage(1, "student passes +117,600", { locator: "By ticket" })]),
    ],
  }),
  contents: [
    content(
      "del_deck",
      2,
      "# Ridership rose 8% in 2026[^c1]\n\nNotes: Start with the total.\n\n---\n\n# Students account for 61% of the rise[^c2]\n\nNotes: Say when the pass was introduced.\n\n---\n\n# Evenings are still empty\n\nNotes: No figure is claimed here.\n\n---\n\n# What we ask the committee\n\nNotes: Pause for questions.\n",
      { media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation" },
    ),
  ],
};

export const website: JobFixture = {
  detail: job({
    id: "job_website",
    title: "Stop closure page",
    request: "A web page that tells passengers which stops are closed.\nWorks on a phone and with a keyboard.",
    status: "complete",
    created_at: at("2026-12-22 09:00"),
    spend: spend("3.40", "0", "8.00"),
    outcome: { status: "complete", headline: "One page with a search for closed stops. It works on a phone and with a keyboard.", summary: "", gaps: [], disclosures: [], said: "", shown: [], not_tried: [], usual: ["It was not opened in Safari or Firefox."], ended_by: "handed_in", digest: nothingToDigest, guesses: [], sent: [], decided_at: at("2026-12-22 10:41") },
    brief: {
      version: 1,
      purpose: "So that nobody waits at a closed stop.",
      audience: "Passengers",
      success: "A passenger finds their stop in under ten seconds.",
      clauses: [clause(1, "Tells passengers which stops are closed."), clause(2, "Works on a phone and with a keyboard.")],
    },
    checks: [
      check("search", 1, "Searching for each closed stop finds it", "passed", { proofs: [{ label: "Test output", kind: "log", content: "6 passed (1.4s)", deliverable_id: "del_site", version: 1, page: null }] }),
      check("keyboard", 2, "Every control can be reached with a keyboard", "passed"),
    ],
    deliverables: [deliverable("del_site", "software", "Website", "stop-closures.zip", [version(1, "2026-12-22 10:36")], { formats: ["zip"] })],
  }),
  contents: [content("del_site", 1, null, { media_type: "application/zip" })],
};

export const blocked: JobFixture = {
  detail: job({
    id: "job_blocked",
    title: "Fuel use by route, 2023",
    request: "Fuel use for each route in 2023, from the supplied files only.",
    status: "blocked",
    created_at: at("2026-12-29 11:00"),
    spend: spend("0.34", "0", "4.00"),
    limits: limits({ source_mode: "supplied_only", budget_usd: "4.00" }, [{ field: "source_mode", layer: "brief", clause_id: "cl_2" }]),
    outcome: {
      status: "blocked",
      headline: "The files do not say which route a bus was on, so fuel cannot be divided between routes.",
      summary: "",
      gaps: [{ text: "No file links buses to routes in 2023.", to_do: "Add the duty sheets of 2023, and go on from there.", finding: "", clause_id: "cl_1", check_id: "ck_link", also: [], resolution: "Closes when you add the 2023 duty sheets." }],
      disclosures: [],
      said: "",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("2026-12-29 11:19"),
    },
    brief: { version: 1, purpose: "", audience: "You", success: "One figure for each route.", clauses: [clause(1, "Fuel use for each route in 2023."), clause(2, "From the supplied files only.")] },
    checks: [
      check("link", 1, "Each figure follows from the files", "could_not_run", { summary: "The fuel records name buses, not routes." }),
      check("supplied", 2, "Only supplied files were used", "passed"),
    ],
  }),
  contents: [],
};

export const cancelled: JobFixture = {
  detail: job({
    id: "job_cancelled",
    title: "Poster for the open day",
    request: "A poster for the depot open day in May.",
    status: "cancelled",
    created_at: at("2026-12-27 15:20"),
    spend: spend("0.88", "0", "3.00"),
    outcome: {
      status: "cancelled",
      headline: "Stopped by you at 15:41.",
      summary: "",
      gaps: [],
      disclosures: ["$0.88 was spent before it stopped.", "One draft is kept."],
      said: "",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "cancelled",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("2026-12-27 15:41"),
    },
    commands: [command("cmd_stop", "", { kind: "cancel", timing: "now", at: at("2026-12-27 15:41"), applied_at: at("2026-12-27 15:41"), applied_at_step: 12 })],
    brief: { version: 1, purpose: "", audience: "Families", success: "", clauses: [clause(1, "A poster for the depot open day in May.")] },
    checks: [check("poster", 1, "The poster can be read from three metres", "not_run")],
    deliverables: [deliverable("del_poster", "design", "Poster", "open-day.md", [version(1, "2026-12-27 15:37")])],
  }),
  contents: [content("del_poster", 1, "# Open day\n\nFerrow Lane depot, Saturday 15 May, 10:00 to 16:00.\n\nSit in the cab. Meet the mechanics. Free.\n")],
};
