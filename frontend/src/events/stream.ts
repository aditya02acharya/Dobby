import type { LiveEvent, TraceEvent } from "@/api/contract";

export type StreamMessage =
  | { kind: "ready"; seq: number }
  | { kind: "event"; event: TraceEvent }
  | { kind: "live"; live: LiveEvent }
  | { kind: "state"; state: StreamState };

/**
 * `lost` means that what is on the page may be out of date. The server ends every stream after a
 * few minutes on purpose, so a short gap is still `open`.
 */
export type StreamState = "connecting" | "open" | "lost";

/** A gap shorter than this is not worth telling anyone about. */
const GRACE = 4_000;
const FIRST_RETRY = 1_000;
const LONGEST_RETRY = 20_000;

/**
 * The connection to `/api/events`.
 *
 * `EventSource` reconnects by itself after a dropped connection, but gives up for good when the
 * server answers with an error, such as 401 or 503. This class then makes a new one, which asks
 * for the events after the last one it saw. The server sends those first, so nothing is missed.
 */
export class EventStream {
  #source: EventSource | null = null;
  #lastSeq: number | null;
  #state: StreamState = "connecting";
  #retryIn = FIRST_RETRY;
  #retry: ReturnType<typeof setTimeout> | undefined;
  #grace: ReturnType<typeof setTimeout> | undefined;
  #closed = false;
  readonly #emit: (message: StreamMessage) => void;

  constructor(emit: (message: StreamMessage) => void, lastSeq: number | null = null) {
    this.#emit = emit;
    this.#lastSeq = lastSeq;
    this.#connect();
  }

  get state(): StreamState {
    return this.#state;
  }

  /** Connects again now, for when the computer wakes up or the network returns. */
  restart(): void {
    if (this.#closed) return;
    clearTimeout(this.#retry);
    this.#retryIn = FIRST_RETRY;
    this.#connect();
  }

  close(): void {
    this.#closed = true;
    clearTimeout(this.#retry);
    clearTimeout(this.#grace);
    this.#source?.close();
  }

  #connect(): void {
    this.#source?.close();
    this.#expectAnswer();
    const source = new EventSource(this.#lastSeq === null ? "/api/events" : `/api/events?after=${this.#lastSeq}`);
    this.#source = source;
    source.addEventListener("ready", (event) => {
      this.#connected();
      this.#lastSeq = Number(event.lastEventId);
      this.#emit({ kind: "ready", seq: this.#lastSeq });
    });
    source.addEventListener("message", (event) => {
      this.#lastSeq = Number(event.lastEventId);
      this.#emit({ kind: "event", event: JSON.parse(event.data as string) as TraceEvent });
    });
    source.addEventListener("live", (event) => {
      this.#emit({ kind: "live", live: JSON.parse(event.data as string) as LiveEvent });
    });
    source.addEventListener("error", () => {
      this.#expectAnswer();
      if (source.readyState !== EventSource.CLOSED || this.#closed) return;
      clearTimeout(this.#retry);
      this.#retry = setTimeout(() => this.#connect(), this.#retryIn);
      this.#retryIn = Math.min(this.#retryIn * 2, LONGEST_RETRY);
    });
  }

  #connected(): void {
    clearTimeout(this.#grace);
    this.#grace = undefined;
    this.#retryIn = FIRST_RETRY;
    this.#change("open");
  }

  #expectAnswer(): void {
    this.#grace ??= setTimeout(() => this.#change("lost"), GRACE);
  }

  #change(state: StreamState): void {
    if (this.#state === state) return;
    this.#state = state;
    this.#emit({ kind: "state", state });
  }
}
