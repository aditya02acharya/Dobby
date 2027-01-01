import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { JobDetail, Why } from "@/api/contract";
import { keys } from "@/api/keys";
import type { JobSearch } from "@/app/search";
import { UseBlank } from "@/components/material/UseBlank";
import { Brief } from "@/views/job/brief/Brief";
import { Ledger } from "@/views/job/brief/Ledger";
import { DecidingProvider } from "@/views/job/digest/deciding";
import { Limits } from "@/views/job/limits/Limits";
import { ClauseNumbers } from "@/views/job/sheet/ClauseNumbers";
import { WorkbookSheet } from "@/views/job/sheet/WorkbookSheet";
import { OriginalLink, sourceWords } from "@/views/job/why/Passage";
import { Rows } from "@/views/job/why/Why";
import type { ProofValue } from "@/views/job/proof";
import { Proof } from "@/views/job/proof";
import { check, command, file as fileOf } from "../fixtures/build.ts";
import { depot } from "../fixtures/jobs/depot.ts";
import { fares } from "../fixtures/jobs/material.ts";
import { settings } from "../fixtures/setup.ts";

function draw(children: ReactNode, more: Partial<ProofValue> = {}) {
  const go = vi.fn<(patch: JobSearch) => void>();
  const instruct = vi.fn<ProofValue["instruct"]>();
  const job: JobDetail = depot.detail;
  const value: ProofValue = { job, search: {}, go, open: () => undefined, mayAct: true, ended: false, about: null, earlier: null, now: { mayAct: true, ended: false }, instruct, ...more };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  client.setQueryData(keys.settings, settings);
  const { container, unmount } = render(
    <QueryClientProvider client={client}>
      <Proof value={value}>
        <DecidingProvider>{children}</DecidingProvider>
      </Proof>
    </QueryClientProvider>,
  );
  return { go, instruct, container, unmount };
}

const claim = (number: number) => depot.detail.claims.find((each) => each.number === number)!;
const chosen = () => document.querySelector<HTMLElement>("td[aria-selected='true']")!;

const why = (rests_on: Why["rests_on"]): Why => ({ title: "", by: "Heron large", at: null, event_seq: null, rests_on, checked: "Quarry 2 compared it with the passage.", if_wrong: "Option B misses the first buses.", open_ref: "" });
const rest = (more: Partial<Why["rests_on"][number]>) => ({ text: "", source_id: null, evidence_id: null, ref: "", guess: false, ...more });

// It links to another page, which needs a router and has nothing to do with this.
vi.mock("@/views/job/JobHead", () => ({ HowItWent: () => null }));

describe("OriginalLink", () => {
  it("offers a page on the web, and no page of the demonstration, which no browser can open", () => {
    const source = depot.detail.sources[0]!;
    render(<OriginalLink source={{ ...source, url: "https://city.example/buses" }} />);
    expect(screen.getByRole("link").textContent).toBe("Open city.example");
    const { container } = render(<OriginalLink source={{ ...source, url: "http://mock-gateway:9000/web/buses" }} />);
    expect(container.textContent).toBe("");
  });
});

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

describe("Ledger", () => {
  it("calls by its button what Dobby put together when somebody pressed it", () => {
    const pressed = { kind: "revise", state: "applied", standing: "in_force" } as const;
    const commands = [command("c_1", "Go on from the result.\n\nStill to do, as the checks have it:\n- Correct the cost.", { ...pressed, put_together: true }), command("c_2", "Write to the chair.", pressed)];
    const { container } = draw(<Ledger />, { job: { ...depot.detail, commands } });
    expect(screen.getByText("Go on")).toBeTruthy();
    expect(screen.getByText("Write to the chair.")).toBeTruthy();
    expect(container.textContent).not.toMatch(/Still to do|from the result/);
  });
});

describe("Brief", () => {
  it("shows lines and marks what Dobby assumed, and leaves out what is as it should be", () => {
    const { container } = draw(<Brief />);
    expect(screen.getAllByText("Dobby assumed this").length).toBe(2);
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

  it("says so too of a document that was changed, and not of code that was repaired", () => {
    const [first] = fares.detail.materials;
    const [file] = depot.detail.deliverables;
    const changed = { ...first!, letter: "A", use: "change" as const, replaced_by: null, covered: { words: "", shown: 0, of: 40, by_program: true } };
    const job = (kind: "document" | "software"): JobDetail => ({ ...fares.detail, status: "partial", materials: [changed], deliverables: [{ ...file!, kind, base: "A" }] });
    const { unmount } = draw(<Brief />, { job: job("document"), ended: true });
    expect(screen.getByText("Only a program went through it")).toBeTruthy();
    unmount();
    draw(<Brief />, { job: job("software"), ended: true });
    expect(screen.queryByText("Only a program went through it")).toBeNull();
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

describe("a line with several checks that are open", () => {
  it("asks once to be checked again, as a second question at the same time is refused", async () => {
    Element.prototype.scrollIntoView = () => undefined; // jsdom has none
    const asked = vi.fn<typeof fetch>(() => Promise.resolve(Response.json({})));
    vi.stubGlobal("fetch", asked);
    const checks = [check("one", 1, "Met", "stale"), check("two", 1, "Is so in the file", "not_run")].map((each) => ({ ...each, clause_id: "cl_x" }));
    const [line] = depot.detail.brief.clauses;
    const brief = { ...depot.detail.brief, clauses: [{ ...line!, id: "cl_x" }] };
    draw(<Brief />, { job: { ...depot.detail, brief, checks }, search: { clause: "cl_x" }, ended: true });
    fireEvent.click(screen.getByRole("button", { name: "Check it again" }));
    await vi.waitFor(() => expect(asked).toHaveBeenCalled());
    const reruns = asked.mock.calls.filter(([url]) => String(url instanceof Request ? url.url : url).endsWith("/rerun"));
    vi.unstubAllGlobals();
    expect(reruns).toHaveLength(1);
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
    expect(screen.queryByText("Dobby assumed this")).toBeNull();
    expect(screen.queryByRole("button", { name: "That is right" })).toBeNull();
  });

  it("offers the words of later as the new line, on an ended job through the next round", () => {
    const later = [{ command_id: "cmd_9", words: "In French", suggestion: "The report is in French." }];
    show(later);
    fireEvent.click(screen.getByRole("button", { name: "Reword the line" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "In your words" }).value).toBe("The report is in French.");
    const ended = draw(<Brief />, { ended: true, search: { clause: "cl_y" }, job: { ...depot.detail, status: "complete", checks: [], brief: { ...depot.detail.brief, clauses: [{ ...line!, id: "cl_y", changed_by: later }] } } });
    fireEvent.click(screen.getAllByRole("button", { name: "Reword the line" }).at(-1)!);
    expect(ended.instruct).toHaveBeenCalledWith({ clauseId: "cl_y", words: "The report is in French." });
  });

  it("asks for a yes until then", () => {
    show([]);
    expect(screen.getByText("Dobby assumed this")).toBeTruthy();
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
  it("are those of the chosen line only, once for each block that answers it", () => {
    vi.stubGlobal("ResizeObserver", class {
      told: () => void;
      constructor(told: () => void) {
        this.told = told;
      }
      observe = () => this.told();
      disconnect = () => undefined;
    });
    // The chosen line is answered twice in the first block and once in the second.
    const sheet = document.createElement("div");
    for (const [from, to, top] of [[0, 10, 100], [10, 20, 144]] as const) {
      const block = document.createElement("p");
      Object.assign(block.dataset, { from, to });
      block.getBoundingClientRect = () => new DOMRect(0, top, 600, 28);
      sheet.append(block);
    }
    const [clause] = depot.detail.brief.clauses;
    const at = (id: string, from: number) => ({ clause: { ...clause!, id, number: 3 }, from, to: from + 1 });
    const places = [at("chosen", 0), at("other", 1), at("chosen", 2), at("chosen", 12)];
    draw(<ClauseNumbers sheet={sheet} places={places} />, { search: { clause: "chosen" } });
    const marks = document.querySelectorAll<HTMLElement>("[data-answers]");
    expect([...marks].map(({ style, textContent }) => [style.top, textContent])).toEqual([["100px", "This answers line 3"], ["144px", "This answers line 3"]]);
    draw(<ClauseNumbers sheet={sheet} places={places} />);
    expect(document.querySelectorAll("[data-answers]"), "none without a choice").toHaveLength(2);
    vi.unstubAllGlobals();
  });
});

describe("UseBlank", () => {
  const handed = { file: fileOf("f", "scheme.pdf") };

  it("does not say that rules are followed before somebody has said so", () => {
    render(<UseBlank name="A" handed={handed} use="follow" origin="inferred" onChoose={() => undefined} />);
    fireEvent.click(screen.getByRole("button", { name: "A: May hold rules to follow, guessed by Dobby" }));
    expect(screen.getByRole("button", { pressed: true }).textContent).toContain("facts");
  });
});
