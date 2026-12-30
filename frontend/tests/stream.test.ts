import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TraceEvent } from "@/api/contract";
import { keys } from "@/api/keys";
import { createInvalidator } from "@/events/invalidate";
import type { StreamMessage } from "@/events/stream";
import { EventStream } from "@/events/stream";

class FakeSource extends EventTarget {
  static CLOSED = 2;
  static opened: FakeSource[] = [];
  readyState = 0;
  readonly url: string;

  constructor(url: string) {
    super();
    this.url = url;
    FakeSource.opened.push(this);
  }
  close(): void {
    this.readyState = 2;
  }
  say(type: string, id: number, data: unknown = {}): void {
    this.readyState = 1;
    this.dispatchEvent(new MessageEvent(type, { lastEventId: String(id), data: JSON.stringify(data) }));
  }
  /** `refused` is an answer such as 503, after which a browser gives up. */
  fail(refused: boolean): void {
    this.readyState = refused ? 2 : 0;
    this.dispatchEvent(new Event("error"));
  }
}

const event = (seq: number, type: string, job: string | null = "j1"): TraceEvent => ({ seq, type, job_id: job, actor: "system", at: "", data: {} });

beforeEach(() => {
  vi.useFakeTimers();
  FakeSource.opened = [];
  vi.stubGlobal("EventSource", FakeSource);
});
afterEach(() => vi.useRealTimers());

function follow() {
  const messages: StreamMessage[] = [];
  const stream = new EventStream((message) => messages.push(message));
  return { stream, messages, last: () => FakeSource.opened.at(-1)! };
}

describe("EventStream", () => {
  it("resumes after the last event when the server refused it", () => {
    const { stream, last } = follow();
    last().say("ready", 7);
    last().say("message", 9, event(9, "check.finished"));
    last().fail(true);
    vi.advanceTimersByTime(1_000);
    expect(FakeSource.opened).toHaveLength(2);
    expect(last().url).toBe("/api/events?after=9");
    stream.close();
  });

  it("leaves reconnecting to the browser after a dropped connection", () => {
    const { stream, last } = follow();
    last().say("ready", 1);
    last().fail(false);
    vi.advanceTimersByTime(2_000);
    expect(FakeSource.opened).toHaveLength(1);
    stream.close();
  });

  it("does not call a short gap lost, but does call a long one", () => {
    const { stream, last } = follow();
    last().say("ready", 1);
    last().fail(false);
    vi.advanceTimersByTime(3_000);
    last().say("ready", 1);
    vi.advanceTimersByTime(5_000);
    expect(stream.state).toBe("open");
    last().fail(false);
    vi.advanceTimersByTime(5_000);
    expect(stream.state).toBe("lost");
    last().say("ready", 1);
    expect(stream.state).toBe("open");
    stream.close();
  });

  it("asks less and less often while the server is away, and stops when closed", () => {
    const { stream, last } = follow();
    for (let attempt = 0; attempt < 8; attempt += 1) {
      last().fail(true);
      vi.advanceTimersByTime(20_000);
    }
    expect(FakeSource.opened).toHaveLength(9);
    stream.close();
    vi.advanceTimersByTime(60_000);
    expect(FakeSource.opened).toHaveLength(9);
  });
});

describe("createInvalidator", () => {
  it("reads a job and the desk again once for several events", () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    const invalidator = createInvalidator(client);
    invalidator.note(event(1, "check.started"));
    invalidator.note(event(2, "check.finished"));
    vi.advanceTimersByTime(200);
    expect(spy.mock.calls.map(([filter]) => filter?.queryKey)).toEqual([keys.job("j1"), keys.desk]);
  });

  it("reads settings again for an event without a job", () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    createInvalidator(client).note(event(1, "settings.changed", null));
    vi.advanceTimersByTime(200);
    expect(spy.mock.calls.map(([filter]) => filter?.queryKey)).toContainEqual(keys.people);
  });
});
