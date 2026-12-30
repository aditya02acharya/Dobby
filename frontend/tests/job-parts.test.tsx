import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Gap, JobDetail, Outcome } from "@/api/contract";
import type { JobSearch } from "@/app/search";
import { Answered } from "@/views/job/brief/Answered";
import { Brief } from "@/views/job/brief/Brief";
import { OutcomeOrNotice } from "@/views/job/Outcome";
import { ClaimNote } from "@/views/job/evidence/ClaimNote";
import { WorkbookSheet } from "@/views/job/sheet/WorkbookSheet";
import type { ProofValue } from "@/views/job/proof";
import { Proof } from "@/views/job/proof";
import { check } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";

function draw(children: ReactNode, more: Partial<ProofValue> = {}) {
  const go = vi.fn<(patch: JobSearch) => void>();
  const instruct = vi.fn<ProofValue["instruct"]>();
  const job: JobDetail = depot.detail;
  const value: ProofValue = { job, search: {}, go, open: () => undefined, mayAct: true, ended: false, about: null, instruct, ...more };
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <Proof value={value}>{children}</Proof>
    </QueryClientProvider>,
  );
  return { go, instruct, container };
}

const claim = (number: number) => depot.detail.claims.find((each) => each.number === number)!;
const chosen = () => document.querySelector<HTMLElement>("td[aria-selected='true']")!;
const nothing = () => undefined;

describe("ClaimNote", () => {
  it("asks two questions of each passage, and answers them separately", () => {
    draw(<ClaimNote claim={claim(4)} current onSelect={nothing} />);
    expect(screen.getAllByText("Located")).toHaveLength(2);
    expect(screen.getAllByText("Supports the claim").map((term) => term.nextElementSibling?.textContent)).toEqual(["Yes", "Only in part"]);
    expect(screen.getAllByText(/not the writer/).length).toBeGreaterThan(0);
    expect(screen.getByText(/^Sources disagree/)).toBeTruthy();
  });

  it("shows the working of a calculation, and leads to what it rests on", () => {
    const { go } = draw(<ClaimNote claim={claim(2)} current onSelect={nothing} />);
    expect(screen.getByText("9,778,076 − 7,423,634 = 2,354,442")).toBeTruthy();
    expect(screen.getByText("The working adds up.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^8\. Option A/ }));
    expect(go).toHaveBeenCalledWith({ claim: 8, check: undefined });
  });

  it("offers no change to someone who may only read", () => {
    draw(<ClaimNote claim={claim(1)} current onSelect={nothing} />, { mayAct: false });
    expect(screen.queryByRole("button", { name: "Change this" })).toBeNull();
  });
});

describe("Brief", () => {
  it("counts only what somebody was asked", () => {
    const questions = depot.detail.questions.map((each) => ({ ...each, asked: false }));
    draw(<Brief />, { job: { ...depot.detail, questions } });
    expect(screen.getByRole("button", { name: "2 to confirm" })).toBeTruthy();
  });
});

describe("WorkbookSheet", () => {
  const content = depot.contents.find((each) => each.deliverable_id === "del_workbook" && each.version === 4)!;

  it("opens at the cell that fails, and says what is wrong with it", () => {
    draw(<WorkbookSheet content={content} onSheet={nothing} />);
    expect(screen.getByText(/a typed number/).textContent).toContain("=D2*D3/100");
    expect(chosen().textContent).toContain("562,061");
  });

  it("moves with the arrow keys and shows the formula behind each cell", () => {
    draw(<WorkbookSheet content={content} onSheet={nothing} />);
    fireEvent.keyDown(screen.getByRole("grid"), { key: "ArrowLeft" });
    expect(chosen().textContent).toBe("412,763");
    expect(document.activeElement?.textContent).toBe("412,763");
    expect(screen.getByText("=C2*C3/100")).toBeTruthy();
  });

  it("opens the proof of the check from its cell", () => {
    const { go } = draw(<WorkbookSheet content={content} onSheet={nothing} />);
    fireEvent.click(chosen());
    expect(go).toHaveBeenCalledWith({ check: "ck_inputs", claim: undefined });
  });
});

describe("Brief", () => {
  const checks = ["The file opens", "Links lead somewhere"].map((name) => check(name, null, name, "not_run"));
  const pending: JobDetail = { ...depot.detail, checks };

  it("folds checks that have yet to run while the job works, and lists them as gaps once it has ended", () => {
    draw(<Brief />, { job: pending });
    expect(screen.getByText("The file opens").closest("details")?.open).toBe(false);
    expect(screen.getByText("The 2 still to run")).toBeTruthy();
    cleanup();
    draw(<Brief />, { job: pending, ended: true });
    expect(screen.getByText("The file opens").closest("details")).toBeNull();
  });
});

describe("OutcomeOrNotice", () => {
  const checks = [check("cost", null, "The total is right", "failed"), check("opens", null, "The file opens", "stale"), check("links", null, "Links lead somewhere", "stale")];
  const gaps: Gap[] = checks.map((each) => ({ text: `${each.name}: open`, check_id: each.id, clause_id: null, resolution: "" }));
  const outcome: Outcome = { status: "partial", headline: "Partial", summary: "", gaps, disclosures: [], shown: [], not_tried: [], ended_by: "handed_in", guesses: [], sent: [], decided_at: "2026-12-30T10:00:00Z" };

  it("makes one thing to do of the checks that a change put out of date", () => {
    draw(<OutcomeOrNotice />, { job: { ...depot.detail, status: "partial", checks, outcome }, ended: true });
    expect(screen.getByText("The total is right: open").closest("details")).toBeNull();
    expect(screen.getByText("Something changed after 2 checks had been made, so they no longer count.")).toBeTruthy();
    expect(screen.getByText("The file opens: open").closest("details")?.open).toBe(false);
    expect(screen.getAllByRole("button", { name: "Check it again" })).toHaveLength(1);
  });
});

describe("Answered", () => {
  it("keeps what the person was asked and said", () => {
    const job = depot.detail;
    const asked = job.questions[0]!;
    const { container } = draw(<Answered />);
    expect(container.textContent).toBe("");
    draw(<Answered />, { job: { ...job, questions: [{ ...asked, answer: "Yes, 9 hours", answered_at: "2026-12-30T10:00:00Z" }] } });
    expect(screen.getByText("1 question answered")).toBeTruthy();
    expect(screen.getByText(asked.text).nextElementSibling?.textContent).toContain("Yes, 9 hours");
  });
});

const unreadable = (id: string): Gap => ({ text: `${id} could not be checked. Nothing has been written yet.`, clause_id: null, check_id: `ck_${id}`, resolution: "" });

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
