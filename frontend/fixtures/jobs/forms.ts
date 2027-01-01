import type { Deliverable, JobDetail } from "../../src/api/contract.ts";
import type { JobFixture } from "../build.ts";
import { check, clause, content, deliverable, job, nothingToDigest, spend, version } from "../build.ts";
import { at } from "../clock.ts";

// The same small question with an answer in each form: words to send, a page to try out, a sheet for
// paper, a picture, a file for another program. And one larger job whose files are used elsewhere.

const ended = (headline: string): JobDetail["outcome"] => ({
  status: "complete", headline, summary: "", gaps: [], disclosures: [], said: "", shown: [], not_tried: [], usual: [],
  ended_by: "handed_in", digest: nothingToDigest, guesses: [], sent: [], decided_at: at("09:06"),
});

const small = (id: string, title: string, request: string, files: Deliverable[]): JobDetail =>
  job({
    id, title, request, mode: "direct", status: "complete", created_at: at("09:04"), spend: spend("0.03", "0", "12.00"), outcome: ended(title),
    checks: [check("answered", null, "The question is answered", "passed", { method: "review" })],
    deliverables: files,
  });

const made = [version(1, "09:06")];

// --- Words to send ------------------------------------------------------------------------------

const letter = `Send it today: he has to answer within a reasonable time once he has it in writing.

\`\`\`copy
Subject: No heating in flat 4 since Sunday

Dear Mr Okafor,

The heating in flat 4 has been off since Sunday evening. It is the third time this winter.
Please have it repaired by Friday, and tell me which day somebody comes.

Kind regards
Mara Lindqvist
\`\`\`

Keep a copy with the two messages from November.`;

// --- A page to try out, and a sheet for paper -----------------------------------------------------

const tiles = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>How many tiles</title>
<style>body{font:18px/1.5 system-ui,sans-serif;margin:0 auto;max-width:36rem;padding:1.5rem}label{display:block;margin:1rem 0}input{font:inherit;width:6rem;padding:.4rem}output{font-size:2.5rem;font-weight:700}</style>
<h1>How many boxes of tiles</h1>
<label>Long, in metres <input id="long" type="number" step="0.1"></label><label>Wide, in metres <input id="wide" type="number" step="0.1"></label>
<p><output id="boxes">Fill in both</output></p><p>A box covers 1.44 square metres. A tenth more is for cuts. <a href="https://tiles.example/rimini">The tile</a></p>
<script>const count=()=>{const area=long.valueAsNumber*wide.valueAsNumber;boxes.textContent=area>0?Math.ceil(area*1.1/1.44)+' boxes':'Fill in both'};long.oninput=wide.oninput=count</script></html>`;

const sheet = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Plants</title>
<style>@page{size:A4;margin:18mm}body{font:18px/1.5 system-ui,sans-serif;margin:0 auto;max-width:44rem;padding:1.5rem}table{width:100%;border-collapse:collapse}td,th{text-align:start;border-bottom:1px solid #888;padding:.6rem 0}</style>
<h1>Water the plants, 2 to 10 January</h1><table><tr><th>Where<th>How much<th>Saturday<th>Wednesday<tr><td>Fern, bathroom<td>One cup<td>☐<td>☐<tr><td>Lemon, stairs<td>Two cups<td>☐<td>☐<tr><td>Cactus<td>Nothing<td><td></table></html>`;

// --- A picture, which is also there as a PDF to print -----------------------------------------------

const owl = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 594"><rect width="420" height="594" fill="#f4ead2"/><path d="M90 250q0-130 120-130t120 130v130q0 120-120 120T90 380z" fill="#7a5230"/><path d="M95 200l10-90 70 45zM325 200l-10-90-70 45z" fill="#5d3d22"/><ellipse cx="210" cy="390" rx="76" ry="96" fill="#d9b98a"/><circle cx="160" cy="235" r="48" fill="#fff"/><circle cx="260" cy="235" r="48" fill="#fff"/><circle cx="168" cy="238" r="22" fill="#1d1a16"/><circle cx="252" cy="238" r="22" fill="#1d1a16"/><path d="M196 262h28l-14 34z" fill="#e39a2b"/><path d="M40 510h340" stroke="#5d3d22" stroke-width="18" stroke-linecap="round"/></svg>`;

// --- A file for another program -------------------------------------------------------------------

const calendar = `BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Dobby//EN
BEGIN:VEVENT
UID:bins-1@dobby
DTSTART;VALUE=DATE:20270105
SUMMARY:Paper bin out tonight
END:VEVENT
BEGIN:VEVENT
UID:bins-2@dobby
DTSTART;VALUE=DATE:20270202
SUMMARY:Paper bin out tonight
END:VEVENT
END:VCALENDAR
`;

const rota = [
  ["Name", "Mon", "Tue", "Wed"],
  ["Ines", "Early", "Early", "Off"],
  ["Tomas", "Late", "Off", "Early"],
  ["Ruth", "Off", "Late", "Late"],
];

export const forms: readonly JobFixture[] = [
  {
    detail: small("job_letter", "Write to the landlord about the heating", "Write to my landlord, Mr Okafor: the heating has been off since Sunday, the third time this winter. Firm, but friendly.", [deliverable("del_letter", "answer", "Answer", "answer.md", made)]),
    contents: [content("del_letter", 1, letter)],
  },
  {
    detail: small("job_tiles", "How many boxes of tiles", "I tile bathrooms all week. Something where I put in the size and see how many boxes I need.", [deliverable("del_tiles", "answer", "How many boxes", "boxes.html", made)]),
    contents: [content("del_tiles", 1, tiles, { media_type: "text/html" })],
    sites: { del_tiles: { "index.html": { type: "text/html", body: tiles } } },
  },
  {
    detail: small("job_plants", "A sheet for whoever waters the plants", "A sheet for the fridge for our neighbour, who waters the plants while we are away.", [deliverable("del_plants", "answer", "Plants", "plants.html", made, { used: "paper" })]),
    contents: [content("del_plants", 1, sheet, { media_type: "text/html" })],
    sites: { del_plants: { "index.html": { type: "text/html", body: sheet } } },
  },
  {
    detail: small("job_owl", "An owl for a door", "Draw an owl for my daughter's door.", [
      deliverable("del_owl", "answer", "Owl", "owl.svg", made, { media_type: "image/svg+xml", used: "paper" }),
      deliverable("del_owl_pdf", "design", "Owl", "owl.pdf", made, { media_type: "application/pdf", used: "paper", same_as: "del_owl" }),
    ]),
    contents: [content("del_owl", 1, owl, { media_type: "image/svg+xml" }), content("del_owl_pdf", 1, null, { media_type: "application/pdf" })],
  },
  {
    // The owl was changed, and the agent did not make the PDF again.
    detail: {
      ...small("job_red_owl", "An owl for a door", "Draw an owl for my daughter's door.", [
        deliverable("del_red_owl", "answer", "Owl", "owl.svg", [version(1, "09:06"), version(2, "09:20")], { media_type: "image/svg+xml", used: "paper" }),
        deliverable("del_red_owl_pdf", "answer", "Owl", "owl.pdf", made, { media_type: "application/pdf", used: "paper", same_as: "del_red_owl", stale_reason: "owl.svg, the same in another form, was changed after it." }),
      ]),
      status: "partial",
      outcome: {
        ...ended("An owl for a door")!,
        status: "partial",
        digest: { ...nothingToDigest, still_to_do: [{ id: "todo_owl", names: ["Owl"], does: "Make sure that every file says the same as the others, with the current figures.", note: "“Owl” is behind the other files.", unchecked: false, may_leave: true, spots: [], clause_ids: [], covers: ["check:ck_facts"] }] },
      },
    },
    contents: [content("del_red_owl", 2, owl.replace("#7a5230", "#b3322b"), { media_type: "image/svg+xml" })],
  },
  {
    detail: small("job_bins", "Bin days for the calendar", "The days the paper bin goes out, for the calendar on my phone.", [
      deliverable("del_bins", "answer", "Bin days", "bins.ics", made, { media_type: "text/calendar", used: "elsewhere", beside: "Open it from an e-mail on the phone: the calendar then asks whether to take all 2 dates." }),
    ]),
    contents: [content("del_bins", 1, calendar, { media_type: "text/calendar" })],
  },
  {
    detail: job({
      id: "job_rota",
      title: "The rota for the first week",
      request: "Make the rota for the first week, to go into our planning program.\nAnd a letter about it for the notice board.",
      status: "complete",
      created_at: at("08:10"),
      spend: spend("0.80", "0", "5.00"),
      outcome: ended("The rota fits everybody’s days off."),
      brief: { version: 1, purpose: "", audience: "The team", success: "", clauses: [clause(1, "A rota that the planning program reads."), clause(2, "A letter for the notice board.")] },
      checks: [check("rota", 1, "The rota can be read", "passed", { deliverable_id: "del_rota", version: 2 }), check("letter", 2, "The letter names every change", "passed", { deliverable_id: "del_notice", version: 1 })],
      deliverables: [
        deliverable("del_rota", "spreadsheet", "Rota", "rota.csv", [version(1, "08:30"), version(2, "08:41")], { media_type: "text/csv", used: "elsewhere", beside: "Import it with “First row is a heading”. Without that, Ines is missing." }),
        deliverable("del_notice", "document", "Notice", "notice.md", [version(1, "08:40")], { used: "paper" }),
      ],
    }),
    contents: [
      content("del_rota", 1, null, { media_type: "text/csv", sheet: [{ name: "rota", rows: rota.slice(0, 3), formulas: {}, truncated: false }] }),
      content("del_rota", 2, null, { media_type: "text/csv", sheet: [{ name: "rota", rows: rota, formulas: {}, truncated: false }] }),
      content("del_notice", 1, "# The first week\n\nInes is off on Wednesday, Ruth on Monday and Tomas on Tuesday."),
    ],
  },
];
