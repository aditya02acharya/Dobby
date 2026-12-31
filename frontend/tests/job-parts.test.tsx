import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Gap, JobDetail, Outcome, Why } from "@/api/contract";
import { keys } from "@/api/keys";
import type { JobSearch } from "@/app/search";
import { Brief } from "@/views/job/brief/Brief";
import { Limits } from "@/views/job/limits/Limits";
import { OutcomeOrNotice } from "@/views/job/Outcome";
import { ClauseNumbers } from "@/views/job/sheet/ClauseNumbers";
import { WorkbookSheet } from "@/views/job/sheet/WorkbookSheet";
import { sourceWords } from "@/views/job/why/Passage";
import { Rows } from "@/views/job/why/Why";
import type { ProofValue } from "@/views/job/proof";
import { Proof } from "@/views/job/proof";
import { check } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { fares } from "../fixtures/jobs/material.ts";
import { settings } from "../fixtures/setup.ts";

function draw(children: ReactNode, more: Partial<ProofValue> = {}) {
  const go = vi.fn<(patch: JobSearch) => void>();
  const instruct = vi.fn<ProofValue["instruct"]>();
  const job: JobDetail = depot.detail;
  const value: ProofValue = { job, search: {}, go, open: () => undefined, mayAct: true, ended: false, about: null, instruct, ...more };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  client.setQueryData(keys.settings, settings);
  const { container } = render(
    <QueryClientProvider client={client}>
      <Proof value={value}>{children}</Proof>
    </QueryClientProvider>,
  );
  return { go, instruct, container };
}

const claim = (number: number) => depot.detail.claims.find((each) => each.number === number)!;
const chosen = () => document.querySelector<HTMLElement>("td[aria-selected='true']")!;

const why = (rests_on: Why["rests_on"]): Why => ({ title: "", by: "Heron large", at: null, event_seq: null, rests_on, checked: "Quarry 2 compared it with the passage.", if_wrong: "Option B misses the first buses.", open_ref: "" });
const rest = (more: Partial<Why["rests_on"][number]>) => ({ text: "", source_id: null, evidence_id: null, ref: "", guess: false, ...more });

describe("Why", () => {
  it("has the same four rows for everything, and leaves out one with nothing in it", () => {
    const { container } = draw(<Rows why={why([rest({ text: "Two rows of the table" })])} />);
    expect([...container.querySelectorAll("dt")].map((term) => term.textContent)).toEqual(["By", "Rests on", "Checked", "If wrong"]);
    const bare = draw(<Rows why={{ ...why([]), if_wrong: "" }} />);
    expect([...bare.container.querySelectorAll("dt")].map((term) => term.textContent)).toEqual(["By", "Checked"]);
  });

  it("quotes a passage in its place, and leads from a figure to the ones it was worked out from", () => {
    const [passage] = claim(1).evidence;
    const { go, container } = draw(<Rows why={why([rest({ evidence_id: passage!.id }), rest({ text: "Option A costs more", ref: "c8" })])} />);
    expect(container.textContent).toContain(passage!.quote);
    fireEvent.click(screen.getByRole("button", { name: "Option A costs more" }));
    expect(go).toHaveBeenCalledWith(expect.objectContaining({ claim: 8, check: undefined }));
  });

  it("writes in blue what Dobby supplied", () => {
    draw(<Rows why={why([rest({ text: "Your list has no year.", guess: true })])} assumed />);
    expect(screen.getByText("Heron large").className).toBe("pencil");
    expect(screen.getByText("Your list has no year.").className).toBe("pencil");
  });
});

describe("WorkbookSheet", () => {
  const content = depot.contents.find((each) => each.deliverable_id === "del_workbook" && each.version === 4)!;

  it("opens at the cell that fails, and says what is wrong with it", () => {
    draw(<WorkbookSheet content={content} />);
    expect(screen.getByText(/a typed number/).textContent).toContain("=D2*D3/100");
    expect(chosen().textContent).toContain("562,061");
  });

  it("moves with the arrow keys and shows the formula behind each cell", () => {
    draw(<WorkbookSheet content={content} />);
    fireEvent.keyDown(screen.getByRole("grid"), { key: "ArrowLeft" });
    expect(chosen().textContent).toBe("412,763");
    expect(document.activeElement?.textContent).toBe("412,763");
    expect(screen.getByText("=C2*C3/100")).toBeTruthy();
  });

  it("lets a remark run on across empty cells instead of pushing the figures out of sight", () => {
    const remark = "Repairs of a bought container are not in the last total.";
    const rows = [["Rent", "8,280"], [remark], [remark, "0"]];
    draw(<WorkbookSheet content={{ ...content, sheet: [{ ...content.sheet[0]!, rows, formulas: {} }] }} />);
    const remarks = screen.getAllByText(remark).filter((each) => each.tagName === "TD");
    expect(remarks.map((cell) => cell.getAttribute("colspan"))).toEqual(["2", null]);
    fireEvent.click(screen.getByText("8,280"));
    fireEvent.keyDown(screen.getByRole("grid"), { key: "ArrowDown" });
    expect(chosen()).toBe(remarks[0]);
  });

  it("opens the proof of the check from its cell", () => {
    const { go } = draw(<WorkbookSheet content={content} />);
    fireEvent.click(chosen());
    expect(go).toHaveBeenCalledWith({ check: "ck_inputs", claim: undefined });
  });
});

describe("Brief", () => {
  it("shows lines and marks what Dobby assumed, and leaves out what is as it should be", () => {
    const { container } = draw(<Brief />);
    expect(screen.getAllByText("Dobby assumed").length).toBe(2);
    expect(container.textContent).not.toMatch(/passed|to confirm|Your files|still to run/);
  });

  it("puts what was not read above the lines, and leaves the rest of the material below", () => {
    const { container } = draw(<Brief />, { job: fares.detail });
    const words = container.textContent;
    expect(words.indexOf("Pages 40 to 55 are scans.")).toBeLessThan(words.indexOf("The program runs on the June figures."));
    expect(screen.getByRole("button", { name: "C, Zone study.pdf" })).toBeTruthy();
    expect(screen.queryByText(/Shown to the model/)).toBeNull();
  });

  it("says at the end what nobody read", () => {
    draw(<Brief />, { job: { ...fares.detail, status: "partial" }, ended: true });
    expect(screen.getByText("Read: Pages 1 to 140 of 312")).toBeTruthy();
  });
});

describe("OutcomeOrNotice", () => {
  const checks = [check("cost", null, "The total is right", "failed"), check("opens", null, "The file opens", "stale"), check("links", null, "Links lead somewhere", "stale")];
  const gaps: Gap[] = checks.map((each) => ({ text: `${each.name}: open`, check_id: each.id, clause_id: null, also: [], resolution: "" }));
  const outcome: Outcome = { status: "partial", headline: "Partial", summary: "", gaps, disclosures: [], shown: [], not_tried: [], ended_by: "handed_in", guesses: [], sent: [], decided_at: "2026-12-30T10:00:00Z" };

  it("makes one thing to do of the checks that a change put out of date", () => {
    draw(<OutcomeOrNotice />, { job: { ...depot.detail, status: "partial", checks, outcome }, ended: true });
    expect(screen.getByText("The total is right: open").closest("details")).toBeNull();
    expect(screen.getByText("Something changed after 2 checks had been made, so they no longer count.")).toBeTruthy();
    expect(screen.getByText("The file opens: open").closest("details")?.open).toBe(false);
    expect(screen.getAllByRole("button", { name: "Check it again" })).toHaveLength(1);
  });

  it("does not repeat the stamp where there are no better words", () => {
    const done = { ...outcome, status: "complete" as const, headline: "Complete", gaps: [] };
    draw(<OutcomeOrNotice />, { job: { ...depot.detail, status: "complete", checks: [], claims: [], outcome: done }, ended: true });
    expect(screen.queryByText("Complete")).toBeNull();
  });
});

const unreadable = (id: string): Gap => ({ text: `${id} could not be checked. Nothing has been written yet.`, clause_id: null, check_id: `ck_${id}`, also: [], resolution: "" });

describe("the gaps of a job in which nothing was written", () => {
  const outcome = { ...depot.detail.if_stopped_now!, headline: "Blocked", gaps: ["file", "one", "two"].map(unreadable) };
  const checks = [check("file", null, "The file opens", "failed"), check("one", null, "One", "could_not_run"), check("two", null, "Two", "could_not_run")];
  const planned = depot.detail.deliverables.map((each) => ({ ...each, current_version: 0, versions: [] }));

  it("are one, and the checks that follow from it are folded away", () => {
    draw(<OutcomeOrNotice />, { ended: true, job: { ...depot.detail, status: "blocked", outcome, checks, deliverables: planned } });
    expect(screen.getByText("2 checks had nothing to look at").closest("details")?.open).toBe(false);
    expect(screen.getByText(/^file could not/).closest("details")).toBeNull();
  });

  it("are folded away for the one file that is missing, too", () => {
    const [missing, ...written] = depot.detail.deliverables;
    const deliverables = [{ ...missing!, current_version: 0, versions: [] }, ...written];
    const about = checks.map((each) => ({ ...each, deliverable_id: missing!.id }));
    draw(<OutcomeOrNotice />, { ended: true, job: { ...depot.detail, status: "partial", outcome, checks: about, deliverables } });
    expect(screen.getByText("2 checks had nothing to look at").closest("details")?.open).toBe(false);
  });

  it("stand each for itself once there is a file", () => {
    draw(<OutcomeOrNotice />, { ended: true, job: { ...depot.detail, status: "partial", outcome, checks } });
    expect(screen.queryByText(/nothing to look at/)).toBeNull();
    expect(screen.getByText(/^two could not/).closest("details")).toBeNull();
  });
});

describe("the foot of a job", () => {
  it("says in one sentence who set what it may not do", () => {
    const [first, second] = depot.detail.brief.clauses;
    const limits: JobDetail["limits"] = {
      ...depot.detail.limits,
      permissions: { ...depot.detail.limits.permissions, share: "deny", publish: "deny" },
      sources: [
        { field: "permissions.share", layer: "brief", clause_id: first!.id },
        { field: "permissions.publish", layer: "brief", clause_id: second!.id },
      ],
    };
    draw(<Limits />, { job: { ...depot.detail, limits } });
    expect(screen.getByText(/^May not/).textContent).toMatch(/Set by line 1 and set by line 2\.$/);
  });
});

describe("a line of the brief that Dobby assumed", () => {
  const [line] = depot.detail.brief.clauses;
  Element.prototype.scrollIntoView = () => undefined; // jsdom has none
  const show = (changed_by: JobDetail["brief"]["clauses"][number]["changed_by"]) =>
    draw(<Brief />, {
      job: { ...depot.detail, brief: { ...depot.detail.brief, clauses: [{ ...line!, id: "cl_x", origin: "assumed", required: false, changed_by }] } },
      search: { clause: "cl_x" },
    });

  it("is no guess any more once the person answered the question about it", () => {
    show([{ command_id: "qu_1", words: "Should it cover the cost? No, only the buses", suggestion: "" }]);
    expect(screen.queryByText("Dobby assumed")).toBeNull();
    expect(screen.queryByRole("button", { name: "That is right" })).toBeNull();
    expect(screen.getByText("Your later words count")).toBeTruthy();
  });

  it("asks for a yes until then", () => {
    show([]);
    expect(screen.getByText("Dobby assumed")).toBeTruthy();
    expect(screen.queryByText(/If there is room/), "nobody said that it can be left out").toBeNull();
    expect(screen.getByRole("button", { name: "That is right" })).toBeTruthy();
  });
});

describe("the line under a source", () => {
  it("is one sentence, whatever the source says of its version", () => {
    const own = { ...depot.detail.sources[0]!, kind: "file" as const, author: "", publisher: "", published_at: null, version: "Last saved 2 May 2026" };
    expect(sourceWords(own, "Page 2", Date.UTC(2026, 11, 30))).toBe("Your file, last saved 2 May 2026, page 2");
  });
});

describe("the numbers in the margin of the sheet", () => {
  it("never lie on top of each other", () => {
    vi.stubGlobal("ResizeObserver", class {
      told: () => void;
      constructor(told: () => void) {
        this.told = told;
      }
      observe = () => this.told();
      disconnect = () => undefined;
    });
    // Three lines are answered by a passage of one line, and one more by the passage below it.
    const sheet = document.createElement("div");
    for (const [from, to, top] of [[0, 10, 100], [10, 20, 144]] as const) {
      const block = document.createElement("p");
      Object.assign(block.dataset, { from, to });
      block.getBoundingClientRect = () => new DOMRect(0, top, 600, 28);
      sheet.append(block);
    }
    const [clause] = depot.detail.brief.clauses;
    const places = [0, 1, 2, 12].map((from) => ({ clause: { ...clause!, id: `c${from}`, number: from + 1 }, from, to: from + 1 }));
    draw(<ClauseNumbers sheet={sheet} places={places} />);
    const tops = screen.getAllByRole("button").map((each) => Number.parseInt(each.style.top, 10));
    expect(tops).toEqual([100, 126, 152, 178]);
    vi.unstubAllGlobals();
  });
});

describe("What a finished job lacks", () => {
  const untried = check("untried", null, "It failed before and passes now", "could_not_run", {
    proofs: [{ label: "To run it yourself", kind: "log", content: "git apply changes.patch", deliverable_id: null, version: null, page: null }],
  });
  const lacking = (checks: (typeof untried)[]) => ({
    ended: true,
    job: {
      ...depot.detail,
      status: "partial" as const,
      checks,
      outcome: { headline: "", guesses: [], disclosures: [], not_tried: [], sent: [], gaps: [{ text: "The repair was not run.", clause_id: null, check_id: untried.id, also: [], resolution: "" }] } as unknown as Outcome,
    },
  });

  it("leads to the commands that show it, and nowhere where there is nothing to see", () => {
    const { go } = draw(<OutcomeOrNotice />, lacking([untried]));
    fireEvent.click(screen.getByRole("button", { name: "Why" }));
    expect(go).toHaveBeenCalledWith(expect.objectContaining({ check: untried.id, claim: undefined }));
  });

  it("offers no proof that is not there", () => {
    draw(<OutcomeOrNotice />, lacking([{ ...untried, proofs: [] }]));
    expect(screen.queryByRole("button", { name: "Why" })).toBeNull();
  });
});
