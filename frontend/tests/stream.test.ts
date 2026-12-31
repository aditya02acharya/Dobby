import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TraceEvent } from "@/api/contract";
import { keys } from "@/api/keys";
import { createInvalidator } from "@/events/invalidate";
import { shareStream } from "@/events/share";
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

  it("waits for the request that is on its way, and then reads once more", async () => {
    const client = new QueryClient();
    const answers: (() => void)[] = [];
    const read = vi.fn<() => Promise<number>>(() => new Promise<number>((resolve) => answers.push(() => resolve(answers.length))));
    const observer = new QueryObserver(client, { queryKey: keys.jobDetail("j1"), queryFn: read });
    const stop = observer.subscribe(() => undefined);
    answers[0]!();
    await vi.advanceTimersByTimeAsync(0);
    const invalidator = createInvalidator(client);
    for (let seq = 1; seq <= 10; seq += 1) {
      invalidator.note(event(seq, "step.finished"));
      await vi.advanceTimersByTimeAsync(200);
    }
    // Ten events later the first request is still the only one, and it was not cancelled.
    expect(read).toHaveBeenCalledTimes(2);
    answers[1]!();
    await vi.advanceTimersByTimeAsync(0);
    expect(observer.getCurrentResult().data).toBe(2);
    await vi.advanceTimersByTimeAsync(200);
    expect(read).toHaveBeenCalledTimes(3);
    answers[2]!();
    await vi.advanceTimersByTimeAsync(500);
    expect(read).toHaveBeenCalledTimes(3);
    stop();
  });

  it("reads a busy job again every two seconds and not at every event", async () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    const invalidator = createInvalidator(client);
    const ofTheJob = () => spy.mock.calls.filter(([filter]) => JSON.stringify(filter?.queryKey) === JSON.stringify(keys.job("j1"))).length;
    invalidator.note(event(1, "step.finished"));
    await vi.advanceTimersByTimeAsync(200);
    expect(ofTheJob(), "the first is on the page at once").toBe(1);
    for (let seq = 2; seq <= 50; seq += 1) {
      invalidator.note(event(seq, "step.finished"));
      await vi.advanceTimersByTimeAsync(200);
    }
    expect(ofTheJob()).toBeLessThanOrEqual(5);
    await vi.advanceTimersByTimeAsync(4_000);
    const last = ofTheJob();
    invalidator.close();
    await vi.advanceTimersByTimeAsync(4_000);
    expect(ofTheJob()).toBe(last);
  });

  it("tells the page of a job that was deleted", () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    createInvalidator(client).note({ ...event(1, "job.deleted", null), data: { job_id: "j1" } });
    vi.advanceTimersByTime(200);
    expect(spy.mock.calls.map(([filter]) => filter?.queryKey)).toEqual([keys.desk, keys.jobs, keys.job("j1")]);
  });

  it("reads settings again for an event without a job", () => {
    const client = new QueryClient();
    const spy = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    createInvalidator(client).note(event(1, "settings.changed", null));
    vi.advanceTimersByTime(200);
    expect(spy.mock.calls.map(([filter]) => filter?.queryKey)).toContainEqual(keys.people);
  });
});

describe("shareStream", () => {
  class FakeChannel extends EventTarget {
    static open: FakeChannel[] = [];
    constructor() {
      super();
      FakeChannel.open.push(this);
    }
    postMessage(data: unknown): void {
      for (const other of FakeChannel.open) if (other !== this) other.dispatchEvent(new MessageEvent("message", { data }));
    }
    close(): void {
      FakeChannel.open = FakeChannel.open.filter((each) => each !== this);
    }
  }

  it("connects for all tabs once, also when a tab without the connection wants a new one", () => {
    FakeChannel.open = [];
    vi.stubGlobal("BroadcastChannel", FakeChannel);
    let held = false;
    const request = (_name: string, _options: unknown, act: () => Promise<void>) => {
      if (held) return new Promise(() => undefined); // waits for its turn
      held = true;
      return act();
    };
    vi.stubGlobal("navigator", { locks: { request } });
    const first = shareStream(() => undefined);
    const heard: StreamMessage[] = [];
    const second = shareStream((message) => heard.push(message));
    FakeSource.opened[0]!.say("ready", 3);
    expect(FakeSource.opened).toHaveLength(1);
    expect(heard).toContainEqual({ kind: "ready", seq: 3 });
    second.restart();
    expect(FakeSource.opened).toHaveLength(2);
    expect(FakeSource.opened[1]!.url).toBe("/api/events?after=3");
    second.close();
    first.close();
    vi.unstubAllGlobals();
  });
});
