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
import { WorkbookSheet } from "@/views/job/sheet/WorkbookSheet";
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
