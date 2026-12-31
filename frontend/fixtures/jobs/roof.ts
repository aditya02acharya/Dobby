import type { Check, Gap } from "../../src/api/contract.ts";
import { check, claim, clause, content, deliverable, job, material, nothingToDigest, passage, question, quoted, receipt, source, spend, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// A result with many gaps, in another language than the page: what a real job left behind.

const PAPER = "del_dach";
const COSTS = "del_kosten";

const paper = `# Entscheidungsvorlage: Neues Dach für das Vereinsheim

## Empfehlung

Wir empfehlen das Dach der Zimmerei Čapek. Es ist zwar teurer, wird aber gefördert und spart Heizkosten.

## Die Angebote

| | Übelhör & Söhne | Zimmerei Čapek |
|---|---|---|
| Preis brutto | 34.007,34 €[^c1] | 41.900 €[^c2] |
| Dämmung | nein | ja |
| Zuschuss | keiner | 8.000 € |
| Bauzeit | 3 Wochen | 5 Wochen |

Der BLSV gibt 20 % Zuschuss, höchstens 8.000 Euro, und nur, wenn gedämmt wird[^c3]. Die Heizkosten sinken um 25 bis 40 %.

## Was fehlt

Auf dem Baukonto sind 27.340,18 Euro. Nach Zuschuss und Baukonto fehlen dem Verein 6.559,82 Euro[^c4].
`;

const mets = [1, 2, 3, 5, 6].map((line) =>
  check(`line${line}`, line, `Requirement ${line}`, "passed", {
    method: "review",
    deliverable_id: PAPER,
    version: 3,
    proofs: [quoted("Wir empfehlen das Dach der Zimmerei Čapek.", PAPER, 3)],
  }),
);

interface Open {
  id: string;
  name: string;
  file: string | null;
  status?: Check["status"];
  summary: string;
  text: string;
  to_do: string;
  gap: string;
  resolution: string;
}

const open: readonly Open[] = [
  {
    id: "support",
    name: "Sources support the claims",
    file: PAPER,
    summary: "1 claim of 3 not supported. First: Statement 2, “Čapek verlangt pauschal 41.900 Euro inklusive Mehrwertsteuer, mit Dämmung, Gerüst und Entsorgung.”: it says more than the source. Die Dachrinnen kommen noch dazu. The same source says: “Dachrinnen in Zink: 2.350 Euro inkl. MwSt. extra.”",
    text: "This is not what its source says: “Čapek verlangt pauschal 41.900 Euro inklusive Mehrwertsteuer, mit Dämmung, Gerüst und Entsorgung.”",
    to_do: "Tell Dobby to correct it or leave it out, or accept it.",
    gap: "“Sources support the claims” in Entscheidungsvorlage Dach did not pass. 1 claim of 3 not supported. First: Statement 2, “Čapek verlangt pauschal 41.900 Euro inklusive Mehrwertsteuer, mit Dämmung, Gerüst und Entsorgung.”: it says more than the source. Die Dachrinnen kommen noch dazu. The same source says: “Dachrinnen in Zink: 2.350 Euro inkl. MwSt. extra.”",
    resolution: "every claim says no more than its passages do",
  },
  {
    id: "inputs",
    name: "Changing an input changes the results",
    file: COSTS,
    summary: "Changing 'Eingaben (Preise)'!B4 from 0.2 moves no formula that reads it.",
    text: "The results in “Kosten über 10 Jahre” do not follow when “Zuschusssatz” is changed.",
    to_do: "Tell Dobby to use formulas, or accept it as it is.",
    gap: "“Changing an input changes the results” in Kosten über 10 Jahre did not pass. Changing 'Eingaben (Preise)'!B4 from 0.2 moves no formula that reads it.",
    resolution: "changing each input moves the results that depend on it",
  },
  {
    id: "totals",
    name: "Totals add up",
    file: COSTS,
    summary: "'Kosten 10 J.; ’neu’'!B13 is labelled a total and shows 84533.3. The numbers add up to 90147.3.",
    text: "The total in B13 on the sheet “Kosten 10 J.; neu” shows 84.533,30, and what stands above it comes to 90.147,30.",
    to_do: "Tell Dobby to correct the total, or accept it.",
    gap: "“Totals add up” in Kosten über 10 Jahre did not pass. 'Kosten 10 J.; ’neu’'!B13 is labelled a total and shows 84533.3. The numbers add up to 90147.3.",
    resolution: "each total equals the numbers it is a total of",
  },
  {
    id: "columns",
    name: "Text fits its columns",
    file: COSTS,
    summary: "'Eingaben (Preise)'!A2, “Preis Übelhör”, is cut off by the cell beside it. So is the text of 4 more cells.",
    text: "The text in A2 on the sheet “Eingaben (Preise)” is cut off by the cell beside it.",
    to_do: "Tell Dobby to widen the column, or accept it as it is.",
    gap: "“Text fits its columns” in Kosten über 10 Jahre did not pass. 'Eingaben (Preise)'!A2, “Preis Übelhör”, is cut off by the cell beside it. So is the text of 4 more cells.",
    resolution: "those columns are wide enough, or their text is wrapped",
  },
  {
    id: "material",
    name: "How much of your material was read",
    file: null,
    summary: "Not opened: E, Belegung Mai.txt.",
    text: "“Belegung Mai.txt” was not opened.",
    to_do: "Tell Dobby to read the rest, or accept it without.",
    gap: "“How much of your material was read” did not pass. Not opened: E, Belegung Mai.txt.",
    resolution: "the rest has been read, or somebody accepts that it was not",
  },
  {
    id: "sourced",
    name: "Facts have a source",
    file: PAPER,
    status: "could_not_run",
    summary: "The reviewer called this “met” but could not show where, so its answer does not count.",
    text: "Nobody could check whether every fact in “Entscheidungsvorlage Dach” has a source.",
    to_do: "Look at it yourself, and accept it if it is right.",
    gap: "“Facts have a source” in Entscheidungsvorlage Dach could not be checked, so it may not hold. The reviewer called this “met” but could not show where, so its answer does not count.",
    resolution: "a reviewer can say where, or a person accepts it",
  },
  {
    id: "conclusions",
    name: "Conclusions follow from what they rest on",
    file: PAPER,
    status: "could_not_run",
    summary: "The reviewer called this “met” but could not show where, so its answer does not count.",
    text: "Nobody could check whether the conclusions of “Entscheidungsvorlage Dach” follow from what they rest on.",
    to_do: "Look at it yourself, and accept it if it is right.",
    gap: "“Conclusions follow from what they rest on” in Entscheidungsvorlage Dach could not be checked, so it may not hold. The reviewer called this “met” but could not show where, so its answer does not count.",
    resolution: "a reviewer can say where, or a person accepts it",
  },
];

const gaps = open.map(({ id, text, to_do, gap, resolution }): Gap => ({ text, to_do, finding: gap, clause_id: null, check_id: `ck_${id}`, also: [], resolution }));

export const roof: JobFixture = {
  detail: job({
    id: "job_roof",
    title: "Entscheidung über das neue Dach des Vereinsheims",
    request: "Vorstand muss am Do entscheiden welches Dach. 2 Seiten auf deutsch, mit Quellen und einer Empfehlung\ndazu eine excel wo ich die Preise ändern kann, 10 Jahre rechnen, mit Zuschuss\nwas fehlt uns das wir das zahlen können?",
    status: "partial",
    created_at: at("2026-12-16 09:02"),
    spend: spend("0.45", "0", "12.00"),
    outcome: {
      status: "partial",
      headline: "This is not what its source says: “Čapek verlangt pauschal 41.900 Euro inklusive Mehrwertsteuer, mit Dämmung, Gerüst und Entsorgung”, and 6 more things are open.",
      summary: "",
      gaps,
      disclosures: [
        "Entscheidungsvorlage Dach: Since version 1, which failed a check, 1 passage was cut or rewritten. The first of them: “Zuschuss; keiner; 8.380 €”",
      ],
      said: "",
      shown: [],
      not_tried: [],
      usual: ["Only the model that did the work has judged it, so it may share its own mistakes. Choose another review model for an independent opinion."],
      ended_by: "handed_in",
      digest: nothingToDigest,
      guesses: [
        { ref: "p1", text: "Gerechnet wird mit Bruttopreisen.", why: "Viele Vereine können keine Vorsteuer abziehen; sonst wären alle Preise niedriger.", changes: "cost", question_id: "qu_1", clause_id: "cl_7" },
        { ref: "line 4", text: "In der Excel-Datei lassen sich die Preise ändern.", why: "Nothing in the request says it in these words.", changes: "result", question_id: null, clause_id: "cl_4" },
      ],
      sent: [],
      decided_at: at("2026-12-16 09:41"),
    },
    brief: {
      version: 1,
      purpose: "Der Vorstand entscheidet am Donnerstag, welches Dach gebaut wird.",
      audience: "Vorstand des Vereins",
      success: "Der Vorstand kann am Donnerstag entscheiden.",
      clauses: [
        clause(1, "Die Vorlage hat zwei Seiten und ist auf Deutsch."),
        clause(2, "Die Vorlage nennt ihre Quellen."),
        clause(3, "Die Vorlage gibt eine Empfehlung, welches Dach gebaut wird."),
        clause(4, "In der Excel-Datei lassen sich die Preise ändern.", { origin: "assumed", why: "Nothing in the request says it in these words.", changes: "result" }),
        clause(5, "Die Excel-Datei rechnet über 10 Jahre und mit Zuschuss."),
        clause(6, "Die Vorlage sagt, was dem Verein zur Finanzierung fehlt."),
        clause(7, "Gerechnet wird mit Bruttopreisen.", { origin: "assumed", required: false, why: "Viele Vereine können keine Vorsteuer abziehen; sonst wären alle Preise niedriger.", changes: "cost" }),
      ],
    },
    questions: [
      question(1, "Soll mit Brutto- oder Nettopreisen gerechnet werden?", {
        assumption: "Gerechnet wird mit Bruttopreisen.",
        why: "Viele Vereine können keine Vorsteuer abziehen; sonst wären alle Preise niedriger.",
        changes: "cost",
        clause_id: "cl_7",
        asked: false,
      }),
    ],
    materials: [
      material("A", "Angebot Übelhör 2026-0417 (1).docx", { receipt: receipt("147 words, 1 table") }),
      material("B", "KV_Čapek_endgültig_NEU.docx", { receipt: receipt("74 words") }),
      material("C", "WG_ Dach - Geld & Zuschuss.eml", { receipt: receipt("Mail message, 1 attachment") }),
      material("D", "heizkosten 2022-2026.csv", { receipt: receipt("6 rows, 4 columns", { unit: "row", total: 6 }), covered: { words: "All 6 rows", shown: 6, of: 6, by_program: false } }),
      material("E", "Belegung Mai.txt", { receipt: receipt("1 line", { unit: "line", total: 1 }), covered: { words: "", shown: 0, of: 1, by_program: false } }),
    ],
    checks: [
      ...mets,
      ...open.map(({ id, name, file, status = "failed", summary }) =>
        check(id, null, name, status, { deliverable_id: file, version: file === COSTS ? 2 : 3, summary, proofs: [{ label: name, kind: "text", content: summary, deliverable_id: null, version: null, page: null }] }),
      ),
    ],
    deliverables: [
      deliverable(PAPER, "document", "Entscheidungsvorlage Dach", "vorlage.md", [version(1, "2026-12-16 09:20", { page_count: 1 }), version(3, "2026-12-16 09:38", { page_count: 1 })]),
      deliverable(COSTS, "spreadsheet", "Kosten über 10 Jahre", "Kosten.xlsx", [version(2, "2026-12-16 09:35")]),
    ],
    sources: [
      source(1, "Angebot", { kind: "file", private: true }),
      source(2, "KV_Čapek_endgültig_NEU.docx", { kind: "file", private: true }),
      source(3, "WG: Dach - Geld & Zuschuss", { kind: "file", private: true }),
    ],
    claims: [
      claim(1, "Übelhör verlangt 34.007,34 Euro brutto", [passage(1, "Summe brutto 34.007,34")]),
      claim(2, "Čapek verlangt pauschal 41.900 Euro inklusive Mehrwertsteuer, mit Dämmung, Gerüst und Entsorgung.", [
        passage(2, "Pauschal 41.900 Euro inkl. MwSt. Gerüst und Entsorgung sind dabei.", { support: "overstated", support_note: "Die Dachrinnen kommen noch dazu.", after: " Dachrinnen in Zink: 2.350 Euro inkl. MwSt. extra." }),
      ]),
      claim(3, "Der BLSV gibt 20 % Zuschuss, höchstens 8.000 Euro, und nur, wenn gedämmt wird.", [
        passage(3, "Der BLSV gibt 20 % Zuschuss auf die Bruttokosten, höchstens aber 8.000 EUR, NUR wenn gedämmt wird."),
      ]),
      claim(4, "Nach Zuschuss und Baukonto fehlen dem Verein 6.559,82 Euro.", [], { kind: "calculation", working: "41.900 - 8.000 - 27.340,18 = 6.559,82", inputs: [2, 3] }),
    ],
  }),
  contents: [
    content(PAPER, 1, paper.replace("8.000 € |", "8.380 € |")),
    content(PAPER, 3, paper),
    content(COSTS, 2, null, {
      media_type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      sheet: [{ name: "Kosten 10 J.", formulas: {}, truncated: false, rows: [["", "Übelhör", "Čapek"], ["Preis brutto", "34007.34", "41900"], ["Heizkosten", "56140", "42105"], ["Zuschuss", "0", "-8000"], ["Summe", "84533.3", "71794.5"]] }],
    }),
  ],
};
