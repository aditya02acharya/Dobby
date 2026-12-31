import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { JobDetail } from "@/api/contract";
import { createQueryClient } from "@/api/client";
import { Brief } from "@/views/job/brief/Brief";
import { EditLine } from "@/views/job/brief/ClauseItem";
import { Instruct } from "@/views/job/brief/Instruct";
import { MoneyLimit } from "@/views/job/limits/blanks";
import { Limits } from "@/views/job/limits/Limits";
import type { ProofValue } from "@/views/job/proof";
import { Proof } from "@/views/job/proof";
import { depot } from "../fixtures/jobs/depot.ts";

// What a person tells a job: it is sent once, nothing written is lost, and a refusal is said.

const job: JobDetail = depot.detail;

// It links to other pages, which needs a router and has nothing to do with this.
vi.mock("@/views/job/limits/Verbs", () => ({ Verbs: () => null }));

function draw(children: ReactNode, about: JobDetail = job) {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => undefined, removeEventListener: () => undefined }));
  const value: ProofValue = { job: about, search: {}, go: () => undefined, open: () => undefined, mayAct: true, ended: false, about: null, earlier: null, now: { mayAct: true, ended: false }, instruct: () => undefined };
  return render(
    <QueryClientProvider client={createQueryClient()}>
      <Proof value={value}>{children}</Proof>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

const refuse = (message: string) => new Response(JSON.stringify({ error: { code: "invalid", message, detail: {} } }), { status: 422 });

describe("an instruction", () => {
  it("is sent once, and what is written meanwhile stays", async () => {
    const sent: unknown[] = [];
    const arrive: (() => void)[] = [];
    vi.stubGlobal("fetch", async (_: string, { method, body }: RequestInit) => {
      if (method === "POST") {
        sent.push(JSON.parse(body as string));
        await new Promise<void>((resolve) => arrive.push(resolve));
        return new Response(JSON.stringify({ ...job.commands[0], id: "cmd_x", text: "Use pounds." }));
      }
      return new Response("{}");
    });
    draw(<Instruct asked={0} />);
    const line = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "What should be different?" });
    fireEvent.change(line, { target: { value: "Use pounds." } });
    fireEvent.keyDown(line, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(sent).toHaveLength(1));
    fireEvent.keyDown(line, { key: "Enter", ctrlKey: true });
    fireEvent.change(line, { target: { value: "And one more thing" } });
    arrive[0]!();
    await waitFor(() => expect(screen.getByRole("button", { name: "Send" }).getAttribute("aria-disabled")).toBeNull());
    expect(sent).toHaveLength(1);
    expect(line.value).toBe("And one more thing");
  });

  it("no longer counts as not sent once it is sent again", async () => {
    let up = false;
    vi.stubGlobal("fetch", async (_: string, { method }: RequestInit) => {
      if (method !== "POST") return new Response("{}");
      return up ? new Response(JSON.stringify({ ...job.commands[0], id: "cmd_x", text: "Use pounds.", status: "received" })) : refuse("The job is locked.");
    });
    draw(<Instruct asked={0} />);
    const line = screen.getByRole("textbox", { name: "What should be different?" });
    fireEvent.change(line, { target: { value: "Use pounds." } });
    fireEvent.keyDown(line, { key: "Enter", ctrlKey: true });
    const again = await screen.findByRole("button", { name: "Send it again" });
    up = true;
    fireEvent.click(again);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Send it again" })).toBeNull());
    expect(screen.getAllByText("Use pounds.", { selector: "p" })).toHaveLength(1);
  });
});

describe("a line in the person's words", () => {
  it("is not saved by the Enter that finishes a word in Japanese, nor twice", async () => {
    const save = vi.fn<(text: string) => Promise<void>>(() => new Promise(() => undefined));
    draw(<EditLine job={job.id} place="line x" text="Old" onSave={save} onClose={() => undefined} />);
    const area = screen.getByRole("textbox");
    fireEvent.change(area, { target: { value: "東京" } });
    fireEvent.keyDown(area, { key: "Enter", isComposing: true });
    expect(save).not.toHaveBeenCalled();
    fireEvent.keyDown(area, { key: "Enter" });
    await waitFor(() => expect(save).toHaveBeenCalledWith("東京"));
    fireEvent.keyDown(area, { key: "Enter" });
    expect(save).toHaveBeenCalledTimes(1);
  });
});

describe("a limit", () => {
  it("says at the foot of the page why it was refused, wherever it was changed", async () => {
    vi.stubGlobal("fetch", async (_: string, { method }: RequestInit) => (method === "PATCH" ? refuse("Your organisation allows at most $20.00.") : new Promise(() => undefined)));
    draw(
      <>
        <Limits />
        <MoneyLimit />
      </>,
    );
    const blank = screen.getAllByRole("textbox", { name: "Spending limit in dollars" })[1]!;
    fireEvent.change(blank, { target: { value: "50" } });
    fireEvent.keyDown(blank, { key: "Enter" });
    expect((await screen.findByRole("alert")).textContent).toBe("Your organisation allows at most $20.00.");
  });
});

it("promises numbered lines only to a job that gets them", () => {
  const asked: JobDetail = { ...job, brief: { ...job.brief, clauses: [] }, materials: [] };
  const promise = "Dobby turns this into numbered lines before it starts.";
  vi.stubGlobal("fetch", async () => new Response("[]"));
  draw(<Brief />, asked);
  expect(screen.getByText(promise)).toBeTruthy();
  draw(<Brief />, { ...asked, mode: "direct" });
  expect(screen.getAllByText(promise)).toHaveLength(1);
});
