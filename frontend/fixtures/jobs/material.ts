import { check, clause, command, content, deliverable, job, material, receipt, source, spend, strand, version } from "../build.ts";
import type { JobFixture } from "../build.ts";
import { at } from "../clock.ts";

// One job with an item for each use of material, and with everything a row may have to say: a paste,
// a gap, hidden secrets, packages that are missing, rules, and an item that replaced another.

const REPAIRED = `"""Weekly fares by zone."""


def fare(zone: str, rates: dict[str, float]) -> float:
    return rates.get(zone.strip().upper(), rates["DEFAULT"])
`;

export const fares: JobFixture = {
  detail: job({
    id: "job_fares",
    title: "Repair the fares program and show the board",
    request: "Why does this fail? Please fix it.\nThen six slides for the board, in our look.",
    status: "running",
    phase: "work",
    activity: "Trying the repaired program on the June figures.",
    created_at: at("08:52"),
    spend: spend("1.42", "0.20", "8.00"),
    brief: {
      version: 1,
      purpose: "So that the board can decide on the new zones.",
      audience: "The board",
      success: "The program runs on the June figures, and the slides show what it gives.",
      clauses: [
        clause(1, "The program runs on the June figures.", { deliverable_ids: ["del_program"] }),
        clause(2, "Six slides in the look of the board deck.", { deliverable_ids: ["del_slides"] }),
      ],
    },
    materials: [
      material("A", "pasted-code.py", {
        media_type: "text/x-python",
        size_bytes: 118_204,
        receipt: receipt("3,012 lines of Python", { unit: "line", total: 3012 }),
        origin: { how: "pasted", job_id: null, job_title: "", deliverable_id: null, version: null, partial: false },
        use: "change",
        use_origin: "guessed",
        covered: { words: "Lines 1 to 420 of 3,012", shown: 420, of: 3012, by_program: true },
      }),
      material("B", "Board deck May.pptx", {
        media_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        size_bytes: 4_820_114,
        receipt: receipt("14 slides, 9 layouts", { unit: "slide", total: 14 }),
        use: "look",
        use_origin: "chosen",
        quotable: false,
      }),
      material("C", "Zone study.pdf", {
        size_bytes: 9_410_882,
        receipt: receipt("312 pages", { unit: "page", total: 312, missing: [{ text: "Pages 40 to 55 are scans.", act: "" }] }),
        covered: { words: "Pages 1 to 140 of 312", shown: 140, of: 312, by_program: false },
      }),
      material("D", "House rules for slides.docx", {
        media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes: 31_870,
        receipt: receipt("2 pages", { unit: "page", total: 2 }),
        use: "follow",
        use_origin: "chosen",
        rules: [
          { text: "One message to a slide.", quote: "Every slide makes one point, and its title says which.", place: "page 1" },
          { text: "Every figure names its source.", quote: "No number without a source line under it.", place: "page 2" },
        ],
        covered: { words: "All 2 pages", shown: 2, of: 2, by_program: false },
      }),
      material("E", "fares.zip", {
        media_type: "application/zip",
        size_bytes: 2_204_310,
        receipt: receipt("214 files, Python", {
          unit: "file",
          total: 214,
          missing: [{ text: "It needs Django, which is not here.", act: "packages" }],
          not_runnable: ["Django"],
          secrets: [{ kind: "password", member: ".env", line: 2, last: "" }],
        }),
        origin: { how: "folder", job_id: null, job_title: "", deliverable_id: null, version: null, partial: false },
        use: "background",
        use_origin: "chosen",
        quotable: false,
        added_at: at("09:52"),
        command_id: "cmd_project",
      }),
    ],
    commands: [command("cmd_project", "This is the project it belongs to.", { materials: ["E"], at: at("09:52") })],
    checks: [check("runs", 1, "The program runs on the June figures", "not_run"), check("look", 2, "It has the look you gave", "not_run")],
    deliverables: [
      deliverable("del_program", "software", "Fares program", "pasted-code.py", [version(1, "10:20")], { base: "A", repairs: true }),
      deliverable("del_slides", "slides", "Board slides", "board-slides.pptx", [], { look: "B" }),
    ],
    sources: [source(1, "Zone study", { kind: "file", private: true, size_chars: 604_000 })],
    strands: [strand("st_lead", "Fares", { steps: 21, spent_usd: "1.42", activity: "Trying the repaired program" })],
  }),
  contents: [content("del_program", 1, REPAIRED, { media_type: "text/x-python" })],
};
