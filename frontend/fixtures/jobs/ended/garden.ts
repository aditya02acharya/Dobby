import type { Guess } from "../../../src/api/contract.ts";
import type { JobFixture } from "../../build.ts";
import { check, claim, clause, content, deliverable, job, material, nothingToDigest, passage, receipt, REVIEWER, source, spend, version } from "../../build.ts";
import { at } from "../../clock.ts";

// Two lines of the brief that can be read in two ways, in German.

const GARDEN = "del_garden";
const files = {
  A: material("A", "Beschluss Gießordnung.txt", {
    media_type: "text/plain",
    size_bytes: 647,
    receipt: receipt("12 lines", { unit: "line", total: 12 }),
    covered: { words: "All 12 lines", shown: 12, of: 12, by_program: false },
  }),
};
const guesses: Guess[] = [
  {
    ref: "line 5",
    text: "Das Merkblatt nennt keine Namen von Vorstandsmitgliedern.",
    why: "Im Beschluss steht nur „der Vorstand“. Mit Namen und Telefonnummer wüssten alle, wen sie fragen können.",
    changes: "little",
    question_id: null,
    clause_id: "cl_5",
  },
];

export const garden: JobFixture = {
  detail: job({
    id: "job_garden",
    title: "Merkblatt zur Gießordnung 2027",
    request: "Schreib ein Merkblatt für unseren Gemeinschaftsgarten zur Gießordnung im Sommer 2027, höchstens eine Seite. Grundlage ist der Beschluss der Mitgliederversammlung im Anhang. Auch die Kinder sollen es verstehen, und alle Ausnahmen müssen drinstehen. Das Blatt hängt am Tor.",
    status: "partial",
    created_at: at("09:00"),
    updated_at: at("09:00:01"),
    spend: spend("0.66", "0", "5.00"),
    outcome: {
      status: "partial",
      headline: "“Alle Ausnahmen stehen darin.” is not met: Die Erlaubnis des Vorstands, in besonderen Fällen Ausnahmen zuzulassen (Nr. 4 Satz 2), wird nicht erwähnt, and 1 more thing is open.",
      summary: "Delivered: giessordnung-2027.md (version 1). 3 of 5 checks passed.",
      gaps: [
        {
          text: "“Alle Ausnahmen stehen darin.” is not met: Die Erlaubnis des Vorstands, in besonderen Fällen Ausnahmen zuzulassen (Nr. 4 Satz 2), wird nicht erwähnt.",
          to_do: "Tell Dobby to change it, or accept it as it is.",
          finding: "Requirement 2, “Alle Ausnahmen stehen darin.”, is not met. Die Erlaubnis des Vorstands, in besonderen Fällen Ausnahmen zuzulassen (Nr. 4 Satz 2), wird nicht erwähnt. Das Merkblatt ist damit streng genommen unvollständig, auch wenn der Beschluss an dieser Stelle keinen konkreten Fall nennt und eine andere Lesart vertretbar wäre.",
          clause_id: "cl_2",
          check_id: "ck_garden2",
          also: [],
          resolution: "this is put right: Ein Satz, dass der Vorstand in besonderen Fällen Ausnahmen zulassen kann.",
        },
        {
          text: "Two readings disagree on whether “Auch Kinder verstehen es.” is met.",
          to_do: "Look at it yourself, and accept it if it is right.",
          finding: "Requirement 3, “Auch Kinder verstehen es.” could not be checked, so it may not hold. Two readings came to different answers. One found a fault: Die Sätze sind überwiegend kurz und sprechen Kinder mit „du“ an, aber Wörter wie „Tröpfchenbewässerung“, „Zeitschaltuhr“ und „Zisterne“ werden nicht erklärt, und je nach Alter der Kinder dürfte mindestens eines davon unbekannt sein. Ein Bild oder eine Erklärung in Klammern könnte genügen. The other found none: Das Merkblatt spricht die Kinder mit „du“ an, hat Sätze von höchstens siebzehn Wörtern und eine Überschrift für jede Frage. Einzelne Fachwörter sind vermutlich nicht allen bekannt, sie betreffen aber eher die Eltern.",
          clause_id: "cl_3",
          check_id: "ck_garden3",
          also: [],
          resolution: "somebody has looked at it and accepts it, or it is changed",
        },
      ],
      disclosures: [
        "Dobby assumed: Das Merkblatt nennt keine Namen von Vorstandsmitgliedern. Im Beschluss steht nur „der Vorstand“. Mit Namen und Telefonnummer wüssten alle, wen sie fragen können.",
      ],
      said: "Ich habe das Merkblatt nicht geändert. Nr. 4 Satz 2 des Beschlusses ist keine Ausnahme, sondern erlaubt dem Vorstand nur, eine zu beschließen; wenn das am Tor steht, fragt jeder, und genau das wollte die Versammlung nach meinem Eindruck vermeiden. Zu den Wörtern: „Tröpfchenbewässerung“ und „Zeitschaltuhr“ stehen so im Beschluss, und eine Umschreibung könnte den Sinn verändern. Die Kinder gießen außerdem in der Regel mit der Kanne, für sie sind die ersten beiden Regeln wichtig, und die sind einfach formuliert.",
      shown: [],
      not_tried: [],
      usual: [],
      ended_by: "handed_in",
      guesses,
      sent: [],
      digest: nothingToDigest,
      decided_at: at("09:00:01"),
    },
    brief: {
      version: 1,
      purpose: "Ein Aushang am Tor des Gartens.",
      audience: "Mitglieder und ihre Kinder",
      success: "Alle wissen, wann sie gießen dürfen.",
      clauses: [
        clause(1, "Das Merkblatt ist höchstens eine Seite lang.", { words: "höchstens eine Seite" }),
        clause(2, "Alle Ausnahmen stehen darin.", { words: "alle Ausnahmen müssen drinstehen" }),
        clause(3, "Auch Kinder verstehen es.", { words: "Auch die Kinder sollen es verstehen" }),
        clause(4, "Es hält sich an den Beschluss der Mitgliederversammlung.", { words: "Grundlage ist der Beschluss der Mitgliederversammlung im Anhang" }),
        clause(5, "Das Merkblatt nennt keine Namen von Vorstandsmitgliedern.", { origin: "assumed", changes: "little", why: "Im Beschluss steht nur „der Vorstand“. Mit Namen und Telefonnummer wüssten alle, wen sie fragen können." }),
      ],
    },
    guesses,
    materials: [files.A],
    checks: [
      check("garden1", 1, "Requirement 1", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# So gießen wir im Sommer 2027", deliverable_id: null, version: null, page: null }],
      }),
      check("garden2", 2, "Requirement 2", "failed", {
        method: "review",
        version: 1,
        summary: "Die Erlaubnis des Vorstands, in besonderen Fällen Ausnahmen zuzulassen (Nr. 4 Satz 2), wird nicht erwähnt. Das Merkblatt ist damit streng genommen unvollständig, auch wenn der Beschluss an dieser Stelle keinen konkreten Fall nennt und eine andere Lesart vertretbar wäre.",
        attempts: 2,
        reviewer: REVIEWER,
        objection: "Ich habe das Merkblatt nicht geändert. Nr. 4 Satz 2 des Beschlusses ist keine Ausnahme, sondern erlaubt dem Vorstand nur, eine zu beschließen; wenn das am Tor steht, fragt jeder, und genau das wollte die Versammlung nach meinem Eindruck vermeiden. Zu den Wörtern: „Tröpfchenbewässerung“ und „Zeitschaltuhr“ stehen so im Beschluss, und eine Umschreibung könnte den Sinn verändern. Die Kinder gießen außerdem in der Regel mit der Kanne, für sie sind die ersten beiden Regeln wichtig, und die sind einfach formuliert.",
        judged_again: true,
        proofs: [
          {
            label: "Where",
            kind: "text",
            content: "Was du neu gesetzt hast, darfst du zwei Wochen lang auch tagsüber gießen",
            deliverable_id: null,
            version: null,
            page: null,
          },
        ],
      }),
      check("garden3", 3, "Requirement 3", "could_not_run", {
        method: "review",
        version: 1,
        summary: "Two readings came to different answers. One found a fault: Die Sätze sind überwiegend kurz und sprechen Kinder mit „du“ an, aber Wörter wie „Tröpfchenbewässerung“, „Zeitschaltuhr“ und „Zisterne“ werden nicht erklärt, und je nach Alter der Kinder dürfte mindestens eines davon unbekannt sein. Ein Bild oder eine Erklärung in Klammern könnte genügen. The other found none: Das Merkblatt spricht die Kinder mit „du“ an, hat Sätze von höchstens siebzehn Wörtern und eine Überschrift für jede Frage. Einzelne Fachwörter sind vermutlich nicht allen bekannt, sie betreffen aber eher die Eltern.",
        reviewer: REVIEWER,
        objection: "Ich habe das Merkblatt nicht geändert. Nr. 4 Satz 2 des Beschlusses ist keine Ausnahme, sondern erlaubt dem Vorstand nur, eine zu beschließen; wenn das am Tor steht, fragt jeder, und genau das wollte die Versammlung nach meinem Eindruck vermeiden. Zu den Wörtern: „Tröpfchenbewässerung“ und „Zeitschaltuhr“ stehen so im Beschluss, und eine Umschreibung könnte den Sinn verändern. Die Kinder gießen außerdem in der Regel mit der Kanne, für sie sind die ersten beiden Regeln wichtig, und die sind einfach formuliert.",
        judged_again: true,
        proofs: [
          { label: "Where", kind: "text", content: "Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat", deliverable_id: null, version: null, page: null },
          { label: "Where", kind: "text", content: "Mit Wasser aus der Zisterne darfst du immer gießen", deliverable_id: null, version: null, page: null },
        ],
      }),
      check("garden4", 4, "Requirement 4", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# So gießen wir im Sommer 2027", deliverable_id: null, version: null, page: null }],
      }),
      check("garden5", 5, "Requirement 5", "passed", {
        method: "review",
        version: 1,
        summary: "It is there.",
        reviewer: REVIEWER,
        proofs: [{ label: "Where", kind: "text", content: "# So gießen wir im Sommer 2027", deliverable_id: null, version: null, page: null }],
      }),
    ],
    deliverables: [deliverable(GARDEN, "document", "Merkblatt", "giessordnung-2027.md", [version(1, "09:00", { page_count: 1 })])],
    sources: [source(1, "Beschluss Gießordnung.txt", { kind: "file", file_id: files.A.id, private: true, size_chars: 636 })],
    claims: [
      claim(1, "September nur vor 9 Uhr und nach 19 Uhr", [
        passage(1, "Vom 1. Mai bis zum 30. September 2027 darf mit Leitungswasser nur vor 9 Uhr und nach 19 Uhr gegossen werden.", {
          start: 105,
          end: 213,
          before: "Beschluss der Mitgliederversammlung vom 14. November 2026\nGemeinschaftsgarten Am Mühlgraben e. V.\n\nNr. 1 ",
          after: `

Nr. 2 Wer aus der Zisterne schöpft, darf jederzeit gießen.

Nr. 3 Rasensprenger sind verboten. Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.

Nr.`,
        }),
      ], { deliverable_ids: [GARDEN] }),
      claim(2, "Mit Wasser aus der Zisterne darfst du immer gießen", [
        passage(1, "Wer aus der Zisterne schöpft, darf jederzeit gießen.", {
          start: 221,
          end: 273,
          before: `November 2026
Gemeinschaftsgarten Am Mühlgraben e. V.

Nr. 1 Vom 1. Mai bis zum 30. September 2027 darf mit Leitungswasser nur vor 9 Uhr und nach 19 Uhr gegossen werden.

Nr. 2 `,
          after: `

Nr. 3 Rasensprenger sind verboten. Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.

Nr. 4 Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden.`,
        }),
      ], { deliverable_ids: [GARDEN] }),
      claim(3, "Rasensprenger sind verboten", [
        passage(1, "Rasensprenger sind verboten.", {
          start: 281,
          end: 309,
          before: `V.

Nr. 1 Vom 1. Mai bis zum 30. September 2027 darf mit Leitungswasser nur vor 9 Uhr und nach 19 Uhr gegossen werden.

Nr. 2 Wer aus der Zisterne schöpft, darf jederzeit gießen.

Nr. 3 `,
          after: " Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.\n\nNr. 4 Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden.",
        }),
      ], { deliverable_ids: [GARDEN] }),
      claim(4, "Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat", [
        passage(1, "Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.", {
          start: 310,
          end: 376,
          before: `September 2027 darf mit Leitungswasser nur vor 9 Uhr und nach 19 Uhr gegossen werden.

Nr. 2 Wer aus der Zisterne schöpft, darf jederzeit gießen.

Nr. 3 Rasensprenger sind verboten. `,
          after: `

Nr. 4 Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden. In besonderen Fällen kann der Vorstand Ausnahmen zulassen.

Nr.`,
        }),
      ], { deliverable_ids: [GARDEN] }),
      claim(5, "Was du neu gesetzt hast, darfst du zwei Wochen lang auch tagsüber gießen", [
        passage(1, "Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden.", {
          start: 384,
          end: 469,
          before: `Nr. 2 Wer aus der Zisterne schöpft, darf jederzeit gießen.

Nr. 3 Rasensprenger sind verboten. Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.

Nr. 4 `,
          after: " In besonderen Fällen kann der Vorstand Ausnahmen zulassen.\n\nNr.",
        }),
      ], { deliverable_ids: [GARDEN] }),
      claim(6, "Beim zweiten Mal gibt es für den Rest des Sommers keinen Schlüssel zum Wasserhahn", [
        passage(1, "Wer sich zweimal nicht daran hält, bekommt für den Rest des Sommers keinen Schlüssel zum Wasserhahn.", {
          start: 536,
          end: 636,
          before: "Nr. 4 Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden. In besonderen Fällen kann der Vorstand Ausnahmen zulassen.\n\nNr. 5 ",
        }),
      ], { deliverable_ids: [GARDEN] }),
    ],
  }),
  contents: [
    content(GARDEN, 1, `# So gießen wir im Sommer 2027

**Von Mai bis September** ist das Wasser knapp. Darum gelten diese Regeln für alle, Große und Kleine.

## Wann du gießen darfst

- Mit Wasser aus dem Hahn gießt du vom 1. Mai bis zum 30. September nur vor 9 Uhr und nach 19 Uhr[^c1].
- Mit Wasser aus der Zisterne darfst du immer gießen[^c2].

## Was nicht geht

- Rasensprenger sind verboten[^c3].
- Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat[^c4].

## Neue Pflanzen

Was du neu gesetzt hast, darfst du zwei Wochen lang auch tagsüber gießen[^c5].

## Wenn sich jemand nicht daran hält

Beim zweiten Mal gibt es für den Rest des Sommers keinen Schlüssel zum Wasserhahn[^c6].
`),
  ],
  sourceTexts: {
    src_1: `Beschluss der Mitgliederversammlung vom 14. November 2026
Gemeinschaftsgarten Am Mühlgraben e. V.

Nr. 1 Vom 1. Mai bis zum 30. September 2027 darf mit Leitungswasser nur vor 9 Uhr und nach 19 Uhr gegossen werden.

Nr. 2 Wer aus der Zisterne schöpft, darf jederzeit gießen.

Nr. 3 Rasensprenger sind verboten. Tröpfchenbewässerung ist erlaubt, wenn sie eine Zeitschaltuhr hat.

Nr. 4 Neu gesetzte Pflanzen dürfen in den ersten zwei Wochen auch tagsüber gegossen werden. In besonderen Fällen kann der Vorstand Ausnahmen zulassen.

Nr. 5 Wer sich zweimal nicht daran hält, bekommt für den Rest des Sommers keinen Schlüssel zum Wasserhahn.`,
  },
};
