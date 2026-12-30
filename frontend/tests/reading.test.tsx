import type { QueryClient } from "@tanstack/react-query";
import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TraceEvent } from "@/api/contract";
import { createQueryClient } from "@/api/client";
import { pictureUrl } from "@/api/deliverables";
import { useDesk } from "@/api/desk";
import { fileName } from "@/api/http";
import { useDeleteJob, useTrace } from "@/api/jobs";
import { keys } from "@/api/keys";
import { useSaveSettings } from "@/api/setup";
import type { Settings } from "@/api/contract";
import { DownloadLink } from "@/components/DownloadLink";
import { forgetDrafts, useDraft } from "@/lib/useDraft";

const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const within = (client: QueryClient) => ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;

const event = (seq: number): TraceEvent => ({ seq, type: "step.started", job_id: "j", actor: "system", at: "", data: {} });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  onlineManager.setOnline(true);
});

describe("reading", () => {
  it("does not need the internet, because Dobby may run on this computer", async () => {
    onlineManager.setOnline(false);
    vi.stubGlobal("fetch", vi.fn(async () => answer({ ready: true })));
    const { result } = renderHook(() => useDesk(), { wrapper: within(createQueryClient()) });
    await waitFor(() => expect(result.current.data).toEqual({ ready: true }));
  });

  it("asks only for what happened since, when a job's record is read again", async () => {
    const record = Array.from({ length: 501 }, (_, index) => event(index + 1));
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (address: string) => {
      const after = Number(new URL(address, "http://dobby").searchParams.get("after"));
      asked.push(String(after));
      return answer(record.filter(({ seq }) => seq > after).slice(0, 500));
    });
    const client = createQueryClient();
    const { result } = renderHook(() => useTrace("j"), { wrapper: within(client) });
    await waitFor(() => expect(result.current.data).toHaveLength(501));
    record.push(event(502));
    await act(() => client.invalidateQueries({ queryKey: keys.job("j") }));
    await waitFor(() => expect(result.current.data).toHaveLength(502));
    expect(asked).toEqual(["0", "500", "501"]);
  });

  it("keeps the address of a picture inside the pictures of its version", () => {
    expect(pictureUrl("j", "d", 2, "../../../../../session")).toBe("/api/jobs/j/deliverables/d/versions/2/pictures/session");
    expect(pictureUrl("j", "d", 2, "charts/costs 1.png")).toBe("/api/jobs/j/deliverables/d/versions/2/pictures/charts/costs%201.png");
  });
});

describe("DownloadLink", () => {
  it("waits for a file that is still being made, and then saves it under its own name", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answers = [
      answer({ error: { code: "not_ready", message: "The PDF is being made.", detail: {} } }, 409),
      new Response("pdf", { headers: { "content-disposition": "attachment; filename*=utf-8''Board%20paper.pdf" } }),
    ];
    vi.stubGlobal("fetch", vi.fn(async () => answers.shift()));
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(this: HTMLAnchorElement) {
      saved.push(this.download);
    });
    Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined });
    render(<DownloadLink href="/api/file">PDF</DownloadLink>, { wrapper: within(createQueryClient()) });
    fireEvent.click(screen.getByRole("link", { name: "PDF" }));
    expect(await screen.findByText(/It is being made/)).toBeTruthy();
    await act(() => vi.advanceTimersByTimeAsync(3_100));
    await waitFor(() => expect(saved).toEqual(["Board paper.pdf"]));
    vi.restoreAllMocks();
  });

  it("says why there is no file, instead of saving the error", async () => {
    vi.stubGlobal("fetch", async () => answer({ error: { code: "invalid", message: "No PDF could be made of this file.", detail: {} } }, 422));
    render(<DownloadLink href="/api/file">PDF</DownloadLink>, { wrapper: within(createQueryClient()) });
    fireEvent.click(screen.getByRole("link", { name: "PDF" }));
    expect((await screen.findByRole("alert")).textContent).toBe("No PDF could be made of this file.");
  });

  it("reads a name in either form", () => {
    expect(fileName('attachment; filename="paper.docx"')).toBe("paper.docx");
    expect(fileName("attachment; filename*=utf-8''B%C3%BCcher.docx")).toBe("Bücher.docx");
    expect(fileName("")).toBe("download");
  });
});

describe("changing", () => {
  it("does not lose the second of two quick changes to the settings", async () => {
    const stored: Partial<Settings>[] = [{ max_parallel_jobs: 1, max_assistants: 1 }];
    const waiting: (() => void)[] = [];
    vi.stubGlobal("fetch", async (_: string, { method, body }: RequestInit) => {
      if (method === "GET") return answer(stored.at(-1));
      await new Promise<void>((resolve) => waiting.push(resolve));
      stored.push(JSON.parse(body as string) as Partial<Settings>);
      return answer(stored.at(-1));
    });
    const client = createQueryClient();
    client.setQueryData(keys.settings, stored[0]);
    const { result } = renderHook(() => useSaveSettings(), { wrapper: within(client) });
    const shown = () => client.getQueryData<Settings>(keys.settings)!;
    await act(async () => result.current.mutate({ ...shown(), max_parallel_jobs: 2 }));
    await act(async () => result.current.mutate({ ...shown(), max_assistants: 3 }));
    await waitFor(() => expect(waiting).toHaveLength(1));
    await act(async () => waiting[0]!());
    await waitFor(() => expect(waiting).toHaveLength(2));
    expect(shown()).toMatchObject({ max_parallel_jobs: 2, max_assistants: 3 });
    await act(async () => waiting[1]!());
    await waitFor(() => expect(stored.at(-1)).toEqual({ max_parallel_jobs: 2, max_assistants: 3 }));
  });

  it("forgets a deleted job", async () => {
    vi.stubGlobal("fetch", async () => new Response(null, { status: 204 }));
    const client = createQueryClient();
    client.setQueryData(keys.jobDetail("j"), {});
    const { result } = renderHook(() => useDeleteJob(), { wrapper: within(client) });
    await act(() => result.current.mutateAsync("j"));
    expect(client.getQueryData(keys.jobDetail("j"))).toBeUndefined();
  });

  it("leaves no drafts behind for the next person", () => {
    const { result } = renderHook(() => useDraft("instruct j"));
    act(() => result.current[1]("Something private"));
    expect(sessionStorage.length).toBe(1);
    forgetDrafts();
    expect(sessionStorage.length).toBe(0);
  });
});
