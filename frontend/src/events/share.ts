import type { StreamMessage, StreamState } from "./stream";
import { EventStream } from "./stream";

const LOCK = "dobby-events";
/** `hello` asks how the connection is, and `restart` asks for a new one. Only the tab that connects can answer. */
type TabMessage = StreamMessage | { kind: "hello" } | { kind: "restart" };

export interface SharedStream {
  restart(): void;
  close(): void;
}

/**
 * One connection for all tabs of this browser.
 *
 * Over HTTP/1.1 a browser opens six connections to a server at most, for all tabs together. With
 * a stream in each, the seventh tab would never load. So the tab that holds a lock connects and
 * passes everything on, and when it closes, the lock and the job go to another.
 *
 * Browsers offer locks only on secure pages (https and localhost). Elsewhere each tab connects.
 */
export function shareStream(receive: (message: StreamMessage) => void): SharedStream {
  if (!("locks" in navigator) || typeof BroadcastChannel === "undefined") {
    const own = new EventStream(receive);
    return { restart: () => own.restart(), close: () => own.close() };
  }

  const channel = new BroadcastChannel(LOCK);
  const finished = new AbortController();
  let lastSeq: number | null = null;
  let leading: EventStream | null = null;

  const note = (message: StreamMessage) => {
    if (message.kind === "ready") lastSeq = message.seq;
    if (message.kind === "event") lastSeq = message.event.seq;
    receive(message);
  };
  const tellState = (state: StreamState) => channel.postMessage({ kind: "state", state } satisfies TabMessage);

  channel.addEventListener("message", ({ data }: MessageEvent<TabMessage>) => {
    if (data.kind === "restart") leading?.restart();
    else if (data.kind !== "hello") note(data);
    else if (leading) tellState(leading.state);
  });
  channel.postMessage({ kind: "hello" } satisfies TabMessage);

  navigator.locks
    .request(LOCK, { signal: finished.signal }, async () => {
      const stream = new EventStream((message) => {
        channel.postMessage(message);
        note(message);
      }, lastSeq);
      leading = stream;
      await new Promise<void>((resolve) => finished.signal.addEventListener("abort", () => resolve(), { once: true }));
      stream.close();
    })
    .catch((error: unknown) => {
      if (!finished.signal.aborted) throw error;
    });

  return {
    restart: () => (leading ? leading.restart() : channel.postMessage({ kind: "restart" } satisfies TabMessage)),
    close: () => {
      finished.abort();
      channel.close();
    },
  };
}
