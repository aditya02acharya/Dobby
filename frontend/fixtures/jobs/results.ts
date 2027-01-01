import type { ChangedFile } from "../../src/api/contract.ts";
import { action, check, claim, clause, content, deliverable, job, material, ME, nothingToDigest, passage, receipt, REVIEWER, source, spend, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// Results that are not a text to read from top to bottom: a repaired program and project, a page
// that runs, a deck made after another one, and a long report with everything an end may have to say.

// --- A repaired program -------------------------------------------------------------------------

const rows = Array.from({ length: 35 }, (_, index) => `    "Z${index + 1}": ${(1.6 + index * 0.15).toFixed(2)},`);
const program = (reading: string) => `"""Adds up the weekly fares by zone."""

import csv
import sys
from collections import defaultdict

# Fares in dollars, as agreed for 2026.
RATES = {
${rows.join("\n")}
}

DISCOUNTS = {"child": 0.5, "student": 0.7, "adult": 1.0}


def fare(zone: str, kind: str) -> float:
    """The price of one ride."""
    return RATES[zone] * DISCOUNTS[kind]


def read_rides(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def by_week(rides: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    weeks: dict[str, list[dict[str, str]]] = defaultdict(list)
    for ride in rides:
        weeks[ride["week"]].append(ride)
    return weeks


def describe(week: str, total: float) -> str:
    return f"{week}\\t{total:.2f}"


def check_columns(rides: list[dict[str, str]]) -> None:
    wanted = {"week", "zone", "kind"}
    missing = wanted - set(rides[0]) if rides else set()
    if missing:
        raise SystemExit(f"Columns are missing: {', '.join(sorted(missing))}")


def total(rides: list[dict[str, str]]) -> float:
    """What the rides of one week brought in.

    A ride is one row of the file from the ticket machines. A row
    that has been cancelled has the kind "void" and costs nothing.
    """
    result = 0.0
    for ride in rides:
        if ride["kind"] == "void":
            continue
${reading}
    return result


def main() -> None:
    rides = read_rides(sys.argv[1])
    check_columns(rides)
    for week, group in sorted(by_week(rides).items()):
        print(describe(week, total(group)))


if __name__ == "__main__":
    main()
`;
const broken = program('        result += fare(ride["zone"], ride["kind"])');
const repaired = program(`        # The machines write "z4 " as well as "Z4".
        zone = ride["zone"].strip().upper()
        result += fare(zone, ride["kind"])`);

/** As the server compares them: every line, with its number before and after. */
export function changed(path: string, before: string, after: string, more: Partial<ChangedFile> = {}): ChangedFile {
  const old = before === "" ? [] : before.replace(/\n$/, "").split("\n");
  const now = after === "" ? [] : after.replace(/\n$/, "").split("\n");
  let from = 0;
  while (from < old.length && old[from] === now[from]) from += 1;
  let same = 0;
  while (same < Math.min(old.length, now.length) - from && old.at(-1 - same) === now.at(-1 - same)) same += 1;
  const lines: ChangedFile["lines"] = [
    ...now.slice(0, from).map((text, index) => ({ kind: "same" as const, before: index + 1, after: index + 1, text })),
    ...old.slice(from, old.length - same).map((text, index) => ({ kind: "removed" as const, before: from + index + 1, after: null, text })),
    ...now.slice(from, now.length - same).map((text, index) => ({ kind: "added" as const, before: null, after: from + index + 1, text })),
    ...now.slice(now.length - same).map((text, index) => ({ kind: "same" as const, before: old.length - same + index + 1, after: now.length - same + index + 1, text })),
  ];
  return {
    path,
    status: before === "" ? "added" : after === "" ? "removed" : "changed",
    added: lines.filter(({ kind }) => kind === "added").length,
    removed: lines.filter(({ kind }) => kind === "removed").length,
    lines,
    runs_by_itself: false,
    ...more,
  };
}

const zones = 'def clean(zone: str) -> str:\n    """The name of a zone as the table has it."""\n    return zone.strip().upper()\n';
const zoneTest = 'from fares.zones import clean\n\n\ndef test_spaces_and_case():\n    assert clean("z4 ") == "Z4"\n';
const conftest = 'import sys\n\nsys.path.insert(0, ".")\n';
const project: Record<string, string> = {
  "README.md": "# Fares\n\nRun `python -m fares june.csv`.\n",
  "conftest.py": conftest,
  "fares/__init__.py": "",
  "fares/__main__.py": repaired,
  "fares/zones.py": zones,
  "tests/test_zones.py": zoneTest,
};

export const repair: JobFixture = {
  detail: job({
    id: "job_repair",
    title: "Repair the weekly fares program",
    request: "It stops on the June file with a KeyError. Fix it, and change nothing else.",
    status: "complete",
    created_at: at("2026-12-21 09:10"),
    spend: spend("0.62", "0", "4.00"),
    outcome: {
      status: "complete",
      headline: "The program stopped at zones written as “z4 ”. It now reads them, and adds up the June file.",
      summary: "",
      gaps: [],
      disclosures: [],
      said: "The machine at Pennard writes a space after the zone. The table has no such zone, so the program stopped.",
      shown: ["It failed before with KeyError in line 87 and passes now."],
      not_tried: ["Only what was changed was tried: it has no tests of its own."],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [{ ref: "line 2", text: "Nothing else is changed.", why: "Nothing in the request says it in these words.", changes: "result", question_id: null, clause_id: "cl_2" }],
      sent: [],
      decided_at: at("2026-12-21 09:31"),
    },
    brief: {
      version: 1,
      purpose: "",
      audience: "You",
      success: "",
      clauses: [clause(1, "The program runs on the June file."), clause(2, "Nothing else is changed.", { origin: "assumed", why: "Nothing in the request says it in these words.", changes: "result" })],
    },
    materials: [
      material("A", "weekly_fares.py", { media_type: "text/x-python", use: "change", use_origin: "chosen", receipt: receipt("103 lines of Python", { unit: "line", total: 103 }), covered: { words: "All 103 lines", shown: 103, of: 103, by_program: false } }),
      material("B", "fares.zip", { media_type: "application/zip", use: "change", use_origin: "chosen", receipt: receipt("5 files, Python", { unit: "file", total: 5 }), covered: { words: "All 5 files", shown: 5, of: 5, by_program: false } }),
    ],
    checks: [
      check("june", 1, "The program runs on the June file", "passed", {
        deliverable_id: "del_fares",
        version: 1,
        proofs: [
          {
            label: "The same cases before and after",
            kind: "table",
            content: "| Case | Before | After |\n| --- | --- | --- |\n| The June file | KeyError: 'z4 ' at line 87 | 4 weeks, $18,204.10 in all |\n| A file without rides | Nothing is printed | Nothing is printed |\n| A cancelled ride | Costs nothing | Costs nothing |",
            deliverable_id: "del_fares",
            version: 1,
            page: null,
          },
          {
            label: "test_reported.py",
            kind: "log",
            content: "def test_reported():\n    assert weekly_fares.total(weekly_fares.read(\"rides-2026-06.csv\")) == Decimal(\"18204.10\")\n",
            deliverable_id: "del_fares",
            version: 1,
            page: null,
          },
        ],
      }),
      check("only", 2, "Nothing else is changed", "passed", { deliverable_id: "del_fares", version: 1 }),
    ],
    deliverables: [
      deliverable("del_fares", "software", "Fares program", "weekly_fares.py", [version(1, "2026-12-21 09:28")], { media_type: "text/x-python", base: "A", repairs: true }),
      deliverable("del_package", "software", "Fares package", "fares.zip", [version(1, "2026-12-21 09:30")], { base: "B", repairs: true }),
    ],
    sources: [source(1, "weekly_fares.py", { kind: "file", private: true, file_id: "file_a_program" })],
    claims: [claim(1, "The program fails where a zone is written as “z4 ”", [passage(1, 'result += fare(ride["zone"], ride["kind"])', { locator: "Line 87" })])],
  }),
  contents: [content("del_fares", 1, repaired, { media_type: "text/x-python" }), content("del_package", 1, null, { media_type: "application/zip" })],
  changes: {
    del_fares: { against: "weekly_fares.py", files: [changed("weekly_fares.py", broken, repaired)], shortened: false },
    del_package: {
      against: "fares.zip",
      files: [changed("conftest.py", "", conftest, { runs_by_itself: true }), changed("fares/__main__.py", broken, repaired), changed("fares/zones.py", "", zones), changed("tests/test_zones.py", "", zoneTest)],
      shortened: false,
    },
  },
  projects: { del_package: project },
};

// --- A program that lacks a package, and the guide that goes with it, in the person's own Word file ----

const GUIDE = [
  "# How to apply for a stop permit",
  "",
  "Fill in the form and send it to the depot.",
  "",
  "## What it costs",
  "",
  "A permit costs $120 for a year.",
  "It is paid by cheque.",
  "",
  "## How long it takes",
  "",
  "You hear from us within six weeks.",
  "",
  "## Who to ask",
  "",
  "Ask at the counter, Monday to Friday.",
].join("\n");
const GUIDE_NOW = GUIDE.replace("$120 for a year.", "$135 for a year.")
  .replace("It is paid by cheque.", "It is paid online, when you apply.")
  .replace("within six weeks", "within ten working days");
const permitViews = (weeks: string) => `from django.http import JsonResponse\n\n\ndef permit(request):\n    return JsonResponse({"answer_in": "${weeks}"})\n`;

export const permits: JobFixture = {
  detail: job({
    id: "job_permits",
    title: "New permit terms in the program and the guide",
    request: "A permit costs $135 now, is paid online and is answered within ten working days. Change the program and our guide.",
    status: "partial",
    created_at: at("2026-12-17 09:00"),
    spend: spend("0.88", "0", "4.00"),
    outcome: {
      status: "partial",
      headline: "Django is not installed here, so nobody has seen it work.",
      summary: "",
      gaps: [
        {
          text: "Django is not installed here, so nobody has seen it work.",
          to_do: "Run it where Django can be used, and accept it if it works.",
          finding: "Django is not here, so 3 checks of Permit program could not be made: “It starts”, “The tests pass” and “Nothing else broke”.",
          clause_id: "cl_1",
          check_id: "ck_starts",
          also: ["ck_tests", "ck_broke"],
          resolution: "Closes when Django is installed.",
        },
      ],
      disclosures: [],
      said: "",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("2026-12-17 09:22"),
    },
    brief: { version: 1, purpose: "", audience: "Applicants", success: "", clauses: [clause(1, "The program gives the new terms."), clause(2, "The guide gives the new terms.")] },
    materials: [
      material("A", "permits.py", { media_type: "text/x-python", use: "change", use_origin: "chosen", receipt: receipt("5 lines of Python", { unit: "line", total: 5, not_runnable: ["Django"] }) }),
      material("B", "Permit guide.docx", {
        media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        use: "change",
        use_origin: "chosen",
        receipt: receipt("1 page", { unit: "page", total: 1 }),
      }),
    ],
    checks: [
      ...(["starts", "tests", "broke"] as const).map((id) =>
        check(id, 1, { starts: "It starts", tests: "The tests pass", broke: "Nothing else broke" }[id], "could_not_run", { deliverable_id: "del_permits", version: 1, summary: "Django is not here." }),
      ),
      check("guide", 2, "The guide gives the new terms", "passed", { deliverable_id: "del_guide", version: 1 }),
    ],
    deliverables: [
      deliverable("del_guide", "document", "Permit guide", "Permit guide.docx", [version(1, "2026-12-17 09:14", { page_count: 1 })], { base: "B", formats: ["docx", "pdf"] }),
      deliverable("del_permits", "software", "Permit program", "permits.py", [version(1, "2026-12-17 09:20")], { media_type: "text/x-python", base: "A", repairs: true }),
    ],
  }),
  contents: [content("del_guide", 1, GUIDE_NOW), content("del_permits", 1, permitViews("ten working days"), { media_type: "text/x-python" })],
  changes: {
    del_guide: { against: "Permit guide.docx", files: [compared("Permit guide.docx", GUIDE, GUIDE_NOW)], shortened: false },
    del_permits: { against: "permits.py", files: [changed("permits.py", permitViews("six weeks"), permitViews("ten working days"))], shortened: false },
  },
};

/** For a text whose lines stay in their places, so that each is the same or replaced. */
function compared(path: string, before: string, after: string): ChangedFile {
  const now = after.split("\n");
  const lines = before.split("\n").flatMap((old, index): ChangedFile["lines"] => {
    const [number, text] = [index + 1, now[index]!];
    if (old === text) return [{ kind: "same", before: number, after: number, text }];
    return [
      { kind: "removed", before: number, after: null, text: old },
      { kind: "added", before: null, after: number, text },
    ];
  });
  const count = lines.filter(({ kind }) => kind === "added").length;
  return { path, status: "changed", added: count, removed: count, lines, runs_by_itself: false };
}

// --- A page that runs ---------------------------------------------------------------------------

const asked = [
  { id: "q1", ask: "Which bus stops at the hospital?", options: ["Route 2", "Route 5", "Route 9"], answer: "Route 5", explain: "Route 5 ends at the hospital. The others pass it." },
  { id: "q2", ask: "What does a child pay in zone 1?", options: ["$0.80", "$1.60", "Nothing"], answer: "$0.80", explain: "A child pays half of $1.60." },
];
const lessonList = {
  title: "Taking the bus alone",
  for: "Ten-year-olds",
  items: asked.map(({ id, ask, options, answer, explain }) => ({ id, kind: "choice" as const, ask, options, answer: [answer], explain })),
};

const lessonPage = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Taking the bus alone</title>
<style>body{font:20px/1.5 Georgia,serif;max-width:40rem;margin:0 auto;padding:1.5rem;color:#1d2a30;background:#fffdf6}h1{line-height:1.1}fieldset{border:0;border-top:2px solid;padding:1rem 0;margin:1rem 0}legend{font-weight:700;padding:0}label{display:block;padding:.4rem 0}button{font:inherit;padding:.5rem 1.4rem;background:#0b5c4b;color:#fff;border:0}output{display:block;font-weight:700;min-height:2em}</style>
<h1>Taking the bus alone</h1><p>Two questions for your first ride. Choose an answer, then check it.</p>
<script type="application/json" id="content">${JSON.stringify({ dobby: 1, ...lessonList })}</script>
<form id="quiz">${asked.map(({ id, ask, options }) => `<fieldset><legend>${ask}</legend>${options.map((option) => `<label><input type="radio" name="${id}" value="${option}"> ${option}</label>`).join("")}</fieldset>`).join("")}
<button id="check" type="submit">Check</button><output id="said"></output></form>
<p style="margin-top:30rem">Ask the driver when you are not sure. Drivers like questions.</p>
<script>const right=${JSON.stringify(Object.fromEntries(asked.map(({ id, answer }) => [id, answer])))};quiz.onsubmit=(e)=>{e.preventDefault();const n=Object.keys(right).filter(k=>quiz[k].value===right[k]).length;said.textContent=n+" of 2 are right."}</script></html>`;

export const lesson: JobFixture = {
  detail: job({
    id: "job_lesson",
    title: "A page to practise taking the bus",
    request: "A page with questions for ten-year-olds who take the bus alone for the first time.\nIt has to work without the internet.",
    status: "complete",
    created_at: at("2026-12-20 13:00"),
    spend: spend("1.10", "0", "5.00"),
    outcome: {
      status: "complete",
      headline: "Two questions for a first ride alone. The page opens without the internet.",
      summary: "",
      gaps: [],
      disclosures: [],
      said: "",
      shown: ["Each of its 2 questions was answered in the page, rightly and wrongly, and was marked so."],
      not_tried: ["The answers were not compared with a source: the page names none."],
      usual: [
        "Nobody it is for has tried it.",
        "It was not opened in Safari or Firefox.",
        "No other model checked the answers, only the one that wrote them.",
        "Only the model that did the work has judged it, so it may share its own mistakes. Choose another review model for an independent opinion.",
      ],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [{ ref: "line 3", text: "The page keeps no record of the answers.", why: "The request says nothing about it.", changes: "little", question_id: null, clause_id: "cl_3" }],
      sent: [],
      decided_at: at("2026-12-20 13:41"),
    },
    brief: {
      version: 1,
      purpose: "So that a child knows what to do at the stop.",
      audience: "Ten-year-olds",
      success: "",
      clauses: [clause(1, "Questions about taking the bus alone."), clause(2, "It works without the internet."), clause(3, "The page keeps no record of the answers.", { origin: "assumed", why: "The request says nothing about it.", changes: "little" })],
    },
    checks: [check("marks", 1, "The page marks every answer rightly", "passed", { deliverable_id: "del_lesson", version: 1 }), check("alone", 2, "It opens without the internet", "passed", { deliverable_id: "del_lesson", version: 1 })],
    deliverables: [deliverable("del_lesson", "interactive", "Taking the bus alone", "taking-the-bus.html", [version(1, "2026-12-20 13:36")], { formats: ["html", "pdf"] })],
  }),
  contents: [content("del_lesson", 1, lessonPage, { media_type: "text/html" })],
  sites: { del_lesson: { "index.html": { type: "text/html", body: lessonPage } } },
  questions: { del_lesson: lessonList },
};

// --- A deck after another one -------------------------------------------------------------------

export const boardDeck: JobFixture = {
  detail: job({
    id: "job_board",
    title: "Four fare slides in the look of the May deck",
    request: "Four slides on the new fares. Make them look like the May deck.",
    status: "complete",
    created_at: at("2026-12-19 10:00"),
    spend: spend("1.31", "0", "5.00"),
    outcome: {
      status: "complete",
      headline: "Four slides in the look of the May deck. Two zones bring in as much as four do now.",
      summary: "",
      gaps: [],
      disclosures: ["Gotham is not installed here. The pictures below use Montserrat; the file asks for Gotham."],
      said: "",
      shown: ["No word, name or picture of Board deck May is left in the slides."],
      not_tried: ["Pages 40 to 55 of Zone study were not read. They are scans."],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [],
      sent: [],
      decided_at: at("2026-12-19 11:02"),
    },
    brief: { version: 1, purpose: "", audience: "The board", success: "", clauses: [clause(1, "Four slides on the new fares."), clause(2, "They look like the May deck.")] },
    materials: [
      material("A", "Zone study.pdf", { receipt: receipt("312 pages", { unit: "page", total: 312 }), covered: { words: "296 of 312 pages", shown: 296, of: 312, by_program: false } }),
      material("B", "Board deck May.pptx", { use: "look", use_origin: "chosen", quotable: false, receipt: receipt("14 slides, 9 layouts", { unit: "slide", total: 14 }) }),
    ],
    checks: [check("four", 1, "There are four slides", "passed"), check("same", 2, "They use the layouts, colours and faces of B", "passed", { deliverable_id: "del_fareslides", version: 1 })],
    deliverables: [deliverable("del_fareslides", "slides", "Fare slides", "new-fares.pptx", [version(1, "2026-12-19 10:58", { page_count: 4 })], { look: "B", formats: ["pptx", "pdf"] })],
    sources: [source(1, "Zone study", { kind: "file", private: true, file_id: "file_zones" })],
    claims: [
      claim(1, "Two zones bring in as much as four do now", [passage(1, "revenue is within 0.4% of the present scheme", { locator: "Page 88" })]),
      claim(2, "One rider in nine pays more", [passage(1, "some riders pay more", { locator: "Page 91", support: "partial", support_note: "The page has no figure for how many." })]),
    ],
  }),
  contents: [
    content("del_fareslides", 1, "# Two zones bring in as much as four[^c1]\n\n---\n\n# One rider in nine pays more[^c2]\n\n---\n\n# The change takes one weekend\n\n---\n\n# What we ask the board\n", {
      media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }),
  ],
};

// --- An end with a lot to say -------------------------------------------------------------------

const places = ["Canal Street", "Tollgate North", "Harle Road", "Ferrow Lane", "Mill Bridge", "Station Square", "Priory Hill", "Quayside", "Hospital", "Dyers Yard"];

export const offer: JobFixture = {
  detail: job({
    id: "job_shelters",
    title: "Which shelters to replace first",
    request: "Say which of our bus shelters to replace first, with costs.\nWrite to the two makers and ask for a price.\nCount in what it costs to close a stop.",
    status: "complete",
    created_at: at("2026-12-18 09:00"),
    spend: spend("3.18", "0", "8.00"),
    outcome: {
      status: "complete",
      headline: "Replace the shelters at Canal Street and Harle Road first; they cost least to close and are the oldest you have.",
      summary: "",
      gaps: [],
      disclosures: ["Dobby assumed: A shelter lasts twenty years."],
      said: "",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [
        { ref: "p1", text: "A shelter lasts twenty years.", why: "Your list gives the year each was built, and no year to replace it.", changes: "result", question_id: "qu_1", clause_id: null },
        { ref: "line 20", text: "Prices are without tax.", why: "Both makers quote that way.", changes: "little", question_id: null, clause_id: "cl_20" },
      ],
      sent: ["act_north", "act_vale"],
      decided_at: at("2026-12-18 10:44"),
    },
    brief: {
      version: 1,
      purpose: "For the budget of 2027.",
      audience: "The works department",
      success: "The department can order the first two.",
      clauses: [
        clause(1, "Say which shelters to replace first."),
        clause(2, "Give the cost of each."),
        clause(3, "Ask both makers for a price."),
        clause(4, "Count in what it costs to close a stop."),
        ...places.map((place, index) => clause(5 + index, `Give the year the shelter at ${place} was built.`)),
        clause(15, "Say who looked at each shelter, and when."),
        clause(16, "Name the maker of each."),
        clause(17, "Leave out shelters that others own."),
        clause(18, "One page."),
        clause(19, "Plain words."),
        clause(20, "Prices are without tax.", { origin: "assumed", why: "Both makers quote that way.", changes: "little" }),
      ],
    },
    questions: [{ id: "qu_1", number: 1, text: "How long does a shelter last?", why: "Your list gives the year each was built, and no year to replace it.", options: [], assumption: "A shelter lasts twenty years.", changes: "result", clause_id: null, asked: false, answer: null, agreed: false, asked_at: at("2026-12-18 09:06"), answered_at: null }],
    actions: [
      action("act_north", "Email to Northern Shelters", { destination: "sales@northern-shelters.example", status: "confirmed", decided_by: ME, decided_at: at("2026-12-18 09:31"), proposed_at: at("2026-12-18 09:24"), receipt: "Accepted by the mail server at 09:31." }),
      action("act_vale", "Email to Vale Street Furniture", { destination: "office@vale-street.example", status: "confirmed", decided_by: ME, decided_at: at("2026-12-18 09:32"), proposed_at: at("2026-12-18 09:24"), receipt: "Accepted by the mail server at 09:32." }),
    ],
    checks: Array.from({ length: 20 }, (_, index) => check(`line_${index + 1}`, index + 1, `Line ${index + 1} is met`, "passed", index % 5 === 0 ? { method: "review", reviewer: REVIEWER } : {})),
    deliverables: [deliverable("del_shelters", "analysis", "Report", "shelters.md", [version(1, "2026-12-18 09:50"), version(2, "2026-12-18 10:40", { page_count: 1, note: "Costs without tax" })])],
    sources: [source(1, "List of shelters", { kind: "file", private: true, file_id: "file_shelters" }), source(2, "Works department, closures 2026", { kind: "file", private: true })],
    claims: [
      claim(1, "The shelter at Canal Street was built in 1998", [passage(1, "Canal Street, 1998", { locator: "Row 4" })]),
      claim(2, "The shelter at Harle Road was built in 2001", [passage(1, "Harle Road, 2001", { locator: "Row 11" })]),
      claim(3, "Closing either stop costs $240 a day", [passage(2, "closure at $240 a day", { locator: "Page 3" })]),
    ],
  }),
  contents: [
    content("del_shelters", 1, "# Which shelters to replace first\n\nReplace the shelters at Canal Street and Harle Road first.\n"),
    content(
      "del_shelters",
      2,
      "# Which shelters to replace first\n\nReplace the shelters at Canal Street and Harle Road first. The first was built in 1998[^c1] and the second in 2001[^c2], and both are past twenty years.\n\nClosing either stop costs $240 a day[^c3]. Every other old shelter stands at a stop that costs more to close.\n",
    ),
  ],
};
