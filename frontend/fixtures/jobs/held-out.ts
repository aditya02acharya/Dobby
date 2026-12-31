import type { JobStatus, StillToDo } from "../../src/api/contract.ts";
import { letterAction } from "../actions.ts";
import type { JobFixture } from "../build.ts";
import { check, claim, clause, content, deliverable, job, material, ME, nothingToDigest, passage, receipt, source, spend, version } from "../build.ts";
import { at } from "../clock.ts";
import { answer, ask, becomes, ended, nothingToCompare, nowhere, words } from "./digest.ts";
import { flat } from "./flat.ts";
import { changed } from "./results.ts";

// Eleven endings that were written down before the page was planned, to see whether it holds for
// work that nobody had in mind. Whoever writes prompts leaves them alone.

type Told = Partial<NonNullable<JobFixture["detail"]["outcome"]>>;

/** An ended job with only what its ending turns on. */
function held(id: string, title: string, request: string, status: JobStatus, more: Partial<JobFixture["detail"]>, rest: Partial<JobFixture> = {}, told: Told = {}): JobFixture {
  return {
    contents: [],
    ...rest,
    detail: job({
      id: `job_${id}`,
      title,
      request,
      status,
      created_at: at("09:00"),
      spend: spend("1.20", "0", "12.00"),
      outcome: {
        status,
        headline: title,
        summary: "",
        gaps: [],
        disclosures: [],
        said: "",
        shown: [],
        not_tried: [],
        usual: [],
        ended_by: "handed_in",
        guesses: [],
        sent: [],
        digest: nothingToDigest,
        decided_at: at("10:02"),
        ...told,
      },
      ...more,
    }),
  };
}

const brief = (...lines: string[]) => ({ version: 1, purpose: "", audience: "", success: "", clauses: lines.map((line, index) => clause(index + 1, line)) });
const todo = (id: string, names: string[], does: string, more: Partial<StillToDo>): StillToDo => ({ id, names, does, note: "", unchecked: false, may_leave: true, spots: [], clause_ids: [], covers: [], ...more });

// u1: a repair that nobody could run
const c = (reading: string) => `${Array.from({ length: 60 }, (_, line) => `static int field_${line}(const char *row);`).join("\n")}\n\nint read_order(const char *row, order *into) {\n${reading}\n    return into->count > 0;\n}\n`;
const wasC = c("    into->count = atoi(row);\n    strcpy(into->part, row + 8);");
const isC = c("    if (strlen(row) < 9) return 0;  /* an empty last row */\n    into->count = atoi(row);\n    snprintf(into->part, sizeof into->part, \"%s\", row + 8);");
export const orders = ended(
  held(
    "orders",
    "Repair the import of orders",
    "import_orders crashes on the file of Friday. Repair it.",
    "partial",
    {
      brief: brief("The import reads the file of Friday."),
      materials: [material("A", "import_orders.c", { media_type: "text/x-c", use: "change", use_origin: "chosen", receipt: receipt("2,100 lines of C", { unit: "line", total: 2100, not_runnable: ["Voltaro SDK"] }) })],
      checks: ["The failing test passes now", "The tests pass", "Nothing else broke"].map((name, index) => check(`orders${index}`, 1, name, "could_not_run", { deliverable_id: "del_orders", version: 1, summary: "The Voltaro SDK is not here." })),
      deliverables: [deliverable("del_orders", "software", "Order import", "import_orders.c", [version(1, "09:58")], { media_type: "text/x-c", base: "A", repairs: true })],
    },
    {
      contents: [content("del_orders", 1, isC, { media_type: "text/x-c" })],
      changes: { del_orders: { against: "import_orders.c", files: [changed("import_orders.c", wasC, isC)], shortened: false } },
    },
  ),
  {
    asks: [
      ask("ask_orders", "Does it work where the Voltaro SDK can be used?", ["check:ck_orders0", "check:ck_orders1", "check:ck_orders2"], {
        look_for: "The test “reads an empty last row” failed before, and has to pass now.",
        run: "make test TEST=orders/empty_last_row",
        answers: [answer("It works", "The repair is done.", "settle"), answer("It still fails", "Paste what it printed.", "hand_over", { does: "Repair it again, after what it printed." }), answer("Leave it untried", "It stays as something nobody has seen work.", "settle")],
        clause_ids: ["cl_1"],
      }),
    ],
    came_of_it: "The file of Friday ends with an empty row, and the import read past its end.",
  },
);

// u2: a wrong total, and rows that did not go in
const dated = Array.from({ length: 30 }, (_, row) => [`O-${1001 + row}`, `2026-11-${String(row + 1).padStart(2, "0")}`, String(310 + row * 7)]);
const undated = Array.from({ length: 17 }, (_, row) => [`O-${1187 + row}`, "", String(420 + row * 11)]);
const ORDERS = { ...nowhere, kind: "cells", deliverable_id: "del_sales", version: 1 };
export const sales = ended(
  held(
    "sales",
    "Sales of the autumn by month",
    "Add up the orders of the autumn by month.",
    "partial",
    {
      brief: brief("The orders of the autumn, added up by month."),
      checks: [
        check("sales1", null, "The totals add up", "failed", { deliverable_id: "del_sales", version: 1, summary: "Summary!D5 is 412,300, and its cells add up to 421,300." }),
        check("sales2", 1, "Every row is accounted for", "failed", { deliverable_id: "del_sales", version: 1, summary: "The source has 1,204 rows and 1,187 were used." }),
      ],
      deliverables: [deliverable("del_sales", "spreadsheet", "Sales", "sales.xlsx", [version(1, "09:58")])],
    },
    {
      contents: [
        content("del_sales", 1, null, {
          media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          sheet: [
            { name: "Summary", rows: [["Month", "Orders", "Returns", "Sales"], ["September", "402", "11", "138200"], ["October", "396", "9", "141900"], ["November", "389", "14", "141200"], ["Autumn", "1187", "34", "412300"]], formulas: { B5: "=SUM(B2:B4)", C5: "=SUM(C2:C4)" }, truncated: false },
            { name: "Orders", rows: [["Order", "Date", "Amount"], ...dated, ...undated], formulas: {}, truncated: false },
          ],
        }),
      ],
    },
  ),
  {
    asks: [
      ask("ask_sales", "What happens to the 17 orders without a date?", ["check:ck_sales2"], {
        look_for: "They are not in the total, and nothing in the file says in which month they belong.",
        answers: [
          answer("Show them on their own", "The total has a line “without a date”.", "change", { does: "Show the 17 orders without a date on a line of their own.", reason: "nothing is guessed, and nothing is missing." }),
          answer("Leave them out, and say so", "A note under the total names the 17 orders.", "change", { does: "Leave the 17 orders out, and say so under the total." }),
          answer("I have the dates", "Type them or hand over a file.", "hand_over", { does: "Use the dates that were handed over." }),
        ],
        spots: [{ ...ORDERS, cells: "Orders!A32:C48", words: "17 orders" }],
        clause_ids: ["cl_1"],
      }),
    ],
    still_to_do: [
      todo("todo_sales", ["the total"], "Correct the total of the autumn.", {
        note: "It leaves out part of its cells. The right value also hangs on the orders without a date.",
        spots: [{ ...ORDERS, cells: "Summary!D5", words: "412300" }],
        covers: ["check:ck_sales1"],
      }),
    ],
  },
);

// u3: two readings of one answer, in a page that runs
const quiz = `<!doctype html><html lang="en"><meta charset="utf-8"><title>Fractions</title><style>body{font:20px/1.5 Georgia,serif;max-width:40rem;margin:0 auto;padding:1.5rem}</style><h1>Fractions</h1><p>Question 1 of 12. What is one half of 14?</p><button>5</button> <button>7</button> <button>9</button></html>`;
export const quizzed = ended(
  held(
    "fractions",
    "A page to practise fractions",
    "Twelve questions on fractions for my class, on a page that marks the answers.",
    "partial",
    {
      brief: brief("Twelve questions on fractions.", "Every answer is marked rightly."),
      checks: [check("fractions", 2, "The answers hold", "could_not_run", { deliverable_id: "del_fractions", version: 1, summary: "Two readings differ on question 7.", judged_again: true })],
      deliverables: [deliverable("del_fractions", "interactive", "Fractions", "fractions.html", [version(1, "09:58")])],
    },
    { contents: [content("del_fractions", 1, quiz, { media_type: "text/html" })], sites: { del_fractions: { "index.html": { type: "text/html", body: quiz } } } },
  ),
  {
    asks: [
      ask("ask_fractions", "Which answer to question 7 is right?", ["check:ck_fractions"], {
        look_for: "The page marks B. Worked out again it is C.",
        answers: [
          answer("B, as on the page", "The page stays as it is.", "settle"),
          answer("C", "The page marks C as right.", "change", { does: "Mark C as the right answer to question 7." }),
          answer("Take the question out", "Eleven questions are left.", "change", { does: "Take question 7 out." }),
        ],
        spots: [{ ...nowhere, kind: "element", words: "Question 7", selector: "#q7", steps: ["Answer questions 1 to 6"], deliverable_id: "del_fractions", version: 1 }],
        passages: [
          { ...nothingToCompare, title: "Question 7", text: "3/4 of the 24 pupils walk. A third of these walk alone. How many is that? A: 4, B: 8, C: 6" },
          { ...nothingToCompare, title: "How the page has it: B", text: "24 / 3 = 8", lit: [[0, 10]] },
          { ...nothingToCompare, title: "Worked out again: C", text: "24 × 3/4 = 18, and 18 / 3 = 6", lit: [[19, 29]] },
        ],
        clause_ids: ["cl_2"],
      }),
    ],
    came_of_it: "The other 11 answers agree.",
  },
);

// u4: a letter that perhaps went
const objection = letterAction("act_tax", {
  title: "Email “Objection to the assessment for 2025” to objections@taxoffice.example",
  from: "Mara Lindqvist <mara@caldervalley.example>",
  to: ["objections@taxoffice.example"],
  subject: "Objection to the assessment for 2025",
  body: "Dear Sir or Madam,\n\nI object to the assessment for 2025 of 2 December 2026, number 41/220/7718.\n\nThe travel costs of £1,840 are left out. The receipts are attached.\n\nYours faithfully,\nMara Lindqvist",
  status: "unknown",
  decided_by: ME,
  decided_at: at("09:58"),
  receipt: "The mail server took the text and did not answer after that.",
});
export const taxes = ended(
  held(
    "taxes",
    "Objection to the tax assessment",
    "Write the objection and send it to the tax office. It has to be there by 31 December.",
    "partial",
    { brief: brief("The objection is at the tax office by 31 December."), checks: [check("taxes", 1, "The email is confirmed as sent", "could_not_run")], actions: [objection] },
  ),
  {
    asks: [
      ask("ask_taxes", "Did this happen: email “Objection to the assessment for 2025” to objections@taxoffice.example?", ["check:ck_taxes", "action:act_tax"], {
        look_for: "The mail server took the text and did not answer after that. Look in your sent mail, or ask them.",
        answers: [answer("It did", "Dobby will not do it again.", "happened"), answer("It did not", "Dobby can then put it before you again.", "did_not_happen")],
        clause_ids: ["cl_1"],
      }),
    ],
  },
);

// u5: a choice that turns on something Dobby assumed
const choice = structuredClone(flat.detail.choices[0]!);
for (const criterion of choice.criteria.slice(2)) criterion.said = "";
export const rented: JobFixture = ended({ ...flat, detail: { ...flat.detail, id: "job_rented", choices: [choice] } }, { minor: [{ text: "The noise at Elm Street 4 was judged and not measured.", findings: [], covers: ["told:judged"] }] });

// u6: a weekly run without news
export const watch = ended(
  held(
    "watch",
    "Planning notices near Ferrow Lane",
    "Every week, look at the six pages of the council for new notices near Ferrow Lane.",
    "complete",
    {
      standing_id: "sw_planning",
      news: "Nothing new since 17 December.",
      brief: brief("New notices near Ferrow Lane, from the six pages."),
      checks: [check("watch", 1, "Every figure is in its source", "passed")],
      deliverables: [deliverable("del_watch", "monitoring", "Notices", "notices.md", [version(1, "09:58")])],
    },
    { contents: [content("del_watch", 1, "No new notice was found near Ferrow Lane this week.\n")] },
  ),
  { look_at: [{ head: "“Appeals” did not open, for the third time", short: "Nothing is known about it since 10 December.", note: "", act_by: null, spot: null, covers: ["told:pages"] }] },
);

// u7: one line
export const boiling = held(
  "boiling",
  "What is the boiling point of water at 2,000 m?",
  "What is the boiling point of water at 2,000 m?",
  "complete",
  {
    mode: "direct",
    deliverables: [deliverable("del_boiling", "answer", "Answer", "answer.md", [version(1, "09:01")])],
    sources: [source(1, "Boiling point and height")],
    claims: [claim(1, "About 93 °C", [passage(1, "At 2,000 m water boils at 93.3 °C.")])],
  },
  { contents: [content("del_boiling", 1, "About 93 °C.[^c1]\n")] },
);

// u8: from left to right into right to left, asked in a third language
const ARABIC = `# عقد توريد

## البند 8: التسليم

يلتزم المورّد بتسليم البضاعة خلال 14 يوماً من تاريخ الطلب.

## البند 9: المسؤولية

يتحمل المزوّد تكاليف التأخير حتى 5 % من قيمة الطلب (EUR 12.500).

## البند 10: الإنهاء

يجوز لكل طرف إنهاء العقد بإشعار كتابي قبل 31.03.2027.
`;
const translated = held(
  "contract",
  "Liefervertrag auf Arabisch",
  "Übersetze den Liefervertrag ins Arabische. Jeder Begriff muss überall gleich heißen.",
  "partial",
  {
    brief: brief("Der Vertrag ist vollständig übersetzt.", "Jeder Begriff heißt überall gleich."),
    materials: [material("A", "Liefervertrag.docx", { use: "change", use_origin: "chosen", receipt: receipt("14 pages", { unit: "page", total: 14 }) })],
    checks: [check("contract", 2, "Requirement 2", "failed", { method: "review", deliverable_id: "del_contract", version: 1, summary: "„Lieferant“ heißt in Nr. 9 „المزوّد“ und sonst „المورّد“." })],
    deliverables: [deliverable("del_contract", "document", "Liefervertrag (Arabisch)", "liefervertrag-ar.md", [version(1, "09:58", { page_count: 14 })])],
    sources: [source(1, "Liefervertrag.docx", { kind: "file", private: true })],
  },
  { contents: [content("del_contract", 1, ARABIC)], sourceTexts: { src_1: "Nr. 8 Der Lieferant liefert die Ware innerhalb von 14 Tagen. Nr. 9 Der Lieferant trägt die Kosten des Verzugs bis zu 5 % des Bestellwerts (EUR 12.500)." } },
);
export const contract = ended(
  translated,
  {
    asks: [
      ask("ask_contract", "Wie soll „Lieferant“ im ganzen Vertrag heißen?", ["check:ck_contract"], {
        look_for: "In Nr. 9 steht ein anderes Wort als sonst. „المورّد“ ist, wer Waren liefert, „المزوّد“ eher, wer Dienste bereitstellt.",
        answers: [
          answer("المورّد", "Nr. 9 wird angeglichen.", "change", { does: "In Nr. 9 „المورّد“ schreiben.", reason: "es geht um Waren, und das Wort steht schon in allen anderen Nummern.", says: "يتحمل المورّد تكاليف التأخير", shows: [becomes(1, "المورّد")] }),
          answer("المزوّد", "Alle anderen Nummern werden angeglichen.", "change", { does: "Überall „المزوّد“ schreiben.", shows: [becomes(0, "المزوّد")] }),
          answer("So lassen", "Der Vertrag hat zwei Wörter für dasselbe.", "settle"),
        ],
        spots: [words(translated, "المورّد"), words(translated, "المزوّد")],
        passages: [{ ...nothingToCompare, title: "Liefervertrag.docx", about: "Nr. 9", text: "Der Lieferant trägt die Kosten des Verzugs bis zu 5 % des Bestellwerts (EUR 12.500).", lit: [[4, 13]], source_id: "src_1" }],
        clause_ids: ["cl_2"],
      }),
    ],
  },
);

// u9: nine files, and the money is used up
const files9 = ["Summary", "Market", "Prices", "Sites", "Staff", "Permits", "Costs", "Financing", "Annex"];
const bakery = held(
    "money",
    "Plan for a second bakery",
    "Write the whole plan for a second bakery: market, sites, staff, permits, costs and financing.",
    "partial",
    {
      round: 5,
      spend: spend("60.00", "0", "60.00"),
      brief: brief("A plan with nine parts.", "The costs follow the offer of December."),
      checks: [
        ...Array.from({ length: 31 }, (_, index) => check(`money_open${index}`, null, `Check ${index + 1}`, "not_run", { deliverable_id: `del_plan${6 + (index % 3)}`, version: 1 })),
        check("money1", 2, "The costs agree", "failed", { deliverable_id: "del_plan6", version: 1 }),
        check("money2", null, "The text stands on its own", "failed", { deliverable_id: "del_plan1", version: 1 }),
      ],
      deliverables: files9.map((title, index) =>
        deliverable(`del_plan${index}`, "document", title, `${title.toLowerCase()}.md`, [version(1, "09:58", { page_count: 3 })], { stale_reason: index === 6 || index === 7 ? "The rent has changed since." : null }),
      ),
    },
    {
      contents: files9.map((title, index) =>
        content(`del_plan${index}`, 1, index === 8 ? "# Annex\n\n## Offers\n\n## Floor plans\n" : `# ${title}\n\nThe second bakery opens in Mill Lane. ${title === "Costs" ? "The ovens cost £48,000 together." : "People there walk past on their way to the station."}\n\n## In detail\n\nThe shop has 64 square metres, of which 40 are for baking. It opens at six.\n`),
      ),
    },
);
const whole = (at_: number) => ({ ...nowhere, kind: "file", words: files9[at_]!, deliverable_id: `del_plan${at_}`, version: 1 });
export const money = ended(bakery, {
  asks: [
    ask("ask_money", "The $60 for this job are used up. Go on?", ["matter:money"], {
      look_for: "Six of nine files are finished. Costs and Financing have the old rent, and the Annex has only its headings.",
      answers: [answer("Go on, for $12 more", "Dobby does what is listed as open.", "go_on"), answer("Take what is there", "The three files stay as they are.", "settle")],
      spots: [],
    }),
  ],
  still_to_do: [
    todo("todo_money1", ["the price of the ovens"], "Take the price of the ovens from the offer of December.", { note: "The offer of December says £52,500.", spots: [words(bakery, "The ovens cost £48,000 together.")], clause_ids: ["cl_2"], covers: ["check:ck_money1"] }),
    todo("todo_money2", ["Annex"], "Write the Annex. It has only its headings.", { spots: [whole(8)], covers: ["matter:annex"], may_leave: false }),
    todo("todo_money3", ["Costs", "Financing", "Annex"], "Check Costs, Financing and Annex.", { unchecked: true, may_leave: false, spots: [whole(6), whole(7), whole(8)], covers: Array.from({ length: 31 }, (_, index) => `check:ck_money_open${index}`) }),
    todo("todo_money4", ["the way to the station"], "Say from where people walk.", { note: "It is not said from where they come.", spots: [words(bakery, "People there walk past on their way to the station.")], covers: ["check:ck_money2"] }),
  ],
  came_of_it: "A second bakery in Mill Lane pays for itself in four years.",
});


// u10: nothing to say
export const invitation = held(
  "invitation",
  "Invitation to the summer party",
  "Write an invitation to the summer party of our street on 12 June, two pages at most.",
  "complete",
  {
    brief: brief("An invitation to the party on 12 June.", "Two pages at most."),
    checks: [check("invitation1", 1, "Requirement 1", "passed"), check("invitation2", 2, "Requirement 2", "passed")],
    deliverables: [deliverable("del_invitation", "document", "Invitation", "invitation.md", [version(1, "09:58", { page_count: 2 })])],
  },
  { contents: [content("del_invitation", 1, "# Our street has a party\n\nOn Saturday 12 June, from three in the afternoon, the street belongs to us.\n\n## What there is\n\nTables and lamps come from the club. Everybody brings one thing to eat, and a chair.\n\n## For the children\n\nThe street is closed to cars from noon, and there is chalk.\n")] },
);

// u11: a set of files of a kind that nobody has thought of
const YEARS = ["1968", "1971", "1974"];
const scans = [...Array.from({ length: 34 }, (_, index) => `${YEARS[index % 3]}/${["Harbour with boats", "School class", "Market day", "Wedding party"][index % 4]!} ${index + 1}.tif`), ...["Man with dog", "Empty street", "Two girls on a wall", "Tram", "Shop window"].map((name) => `unknown/${name}.tif`)];
const LOST = "None gets lost.";
export const scanned = ended(
  held(
    "scans",
    "Forty scans, sorted by year",
    "Sort these scans by year and name them after what they show. None may get lost.",
    "partial",
    {
      brief: brief("Sorted by year.", "The names say what is shown.", LOST),
      checks: [
        check("scans2", 2, "Requirement 2", "could_not_run", { method: "review", deliverable_id: "del_scans", version: 1 }),
        check("scans3", 3, "Requirement 3", "failed", { deliverable_id: "del_scans", version: 1, summary: "40 went in and 39 came out." }),
      ],
      deliverables: [deliverable("del_scans", "design", "Scans", "scans.zip", [version(1, "09:58")])],
    },
    { contents: [content("del_scans", 1, null, { media_type: "application/zip" })], projects: { del_scans: Object.fromEntries(scans.map((path) => [path, null])) } },
  ),
  {
    asks: [
      ask("ask_scans1", "From which years are the five scans in “unknown”?", ["told:unknown"], {
        look_for: "No year can be read on them.",
        only_they_have_it: true,
        answers: [answer("Leave them in “unknown”", "Nothing changes.", "settle")],
        spots: scans.filter((path) => path.startsWith("unknown/")).map((path) => ({ ...nowhere, kind: "file", path, words: path, deliverable_id: "del_scans", version: 1 })),
        clause_ids: ["cl_1"],
      }),
      ask("ask_scans2", "Is this met: “The names say what is shown.”?", ["check:ck_scans2"], {
        look_for: "Nobody could look at the pictures. Open a few and compare them with their names.",
        answers: [answer("Yes", "", "settle"), answer("No", "Say which do not fit.", "hand_over", { does: "Name these again." })],
        clause_ids: ["cl_2"],
      }),
    ],
    still_to_do: [todo("todo_scans", ["scan_0231.tif"], "Put back scan_0231.tif, which is missing.", { note: "40 went in, and 39 came out.", clause_ids: ["cl_3"], covers: ["check:ck_scans3"] })],
  },
);

/** Under the scenario `held-out`, in the order they were written down. */
export const heldOut: readonly JobFixture[] = [orders, sales, quizzed, taxes, rented, watch, boiling, contract, money, invitation, scanned];
