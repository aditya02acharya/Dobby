import { useCallback, useMemo, useSyncExternalStore } from "react";
import type { FileInfo, MaterialIn, MaterialUse } from "@/api/contract";
import type { HowHanded } from "@/api/files";
import { fileUrl, forgetFile, MOST_BYTES, sendFile } from "@/api/files";
import { ApiError, fetchText } from "@/api/http";
import type { Folder } from "@/lib/folder";
import { isProject, pack, sourceOf } from "@/lib/folder";
import type { Paste, PasteKind } from "@/lib/paste";
import { freeName, nameInTrace, nameOf } from "@/lib/paste";
import { DRAFT_PREFIX, whenForgotten } from "@/lib/useDraft";
import type { Handed } from "@/lib/uses";
import { guessUse } from "@/lib/uses";
import { sizeWords } from "@/lib/size";
import { list } from "@/lib/words";

// What a person is handing over and has not sent yet: with a new job, an instruction, an answer or a
// line. Each place has a list of its own, kept in this tab like the words beside it. A file goes on its
// way at once, so that Dobby has read it by the time it is needed.

/** Where the caret was when a text was pasted. */
export interface PastedAt {
  line: number;
  at: number;
}

export interface Item {
  /** Stays with the item when others go. On a new job it is the letter too. */
  key: number;
  name: string;
  size: number;
  how: HowHanded;
  /** What Dobby read of it. Null until it has arrived. */
  file: FileInfo | null;
  sent: number;
  problem: string | null;
  /** Null as long as nobody has chosen. */
  use: MaterialUse | null;
  quotable: boolean | null;
  /** The person lets the models see what looks like a secret in it. */
  showSecrets: boolean;
  /** Names what arrived together. */
  group: string;
  /** The letter of what it takes the place of, in a job. */
  replaces: string | null;
  what?: PasteKind;
  at?: PastedAt;
  project?: boolean;
  leftOut?: string[];
}

const EMPTY: readonly Item[] = [];
const PREFIX = `${DRAFT_PREFIX}material `;
const lists = new Map<string, readonly Item[]>();
const listeners = new Set<() => void>();

/** What is still on its way, or failed and can be sent again. It does not outlast the page. */
const held = new Map<string, Blob>();
const underWay = new Map<string, AbortController>();
const heldAs = (place: string, key: number) => `${place} ${key}`;

/** Says when an item is taken away, or sent anew. What was on its way for it must not arrive as another. */
function begin(called: string): AbortSignal {
  underWay.get(called)?.abort();
  const stop = new AbortController();
  underWay.set(called, stop);
  return stop.signal;
}

function letGo(called: string): void {
  underWay.get(called)?.abort();
  underWay.delete(called);
  held.delete(called);
}

/** What one place has as it is this moment, for sending. */
export function itemsAt(place: string): readonly Item[] {
  const known = lists.get(place);
  if (known) return known;
  let kept = EMPTY;
  try {
    kept = (JSON.parse(sessionStorage.getItem(PREFIX + place) ?? "null") as Item[] | null) ?? EMPTY;
  } catch {
    // Unreadable or blocked: an empty list is right.
  }
  lists.set(place, kept);
  return kept;
}

function store(place: string, items: readonly Item[]): void {
  lists.set(place, items);
  try {
    const arrived = items.filter(({ file }) => file !== null);
    if (arrived.length > 0) sessionStorage.setItem(PREFIX + place, JSON.stringify(arrived));
    else sessionStorage.removeItem(PREFIX + place);
  } catch {
    // Storage is off or full. The list then lasts as long as the page.
  }
  for (const listener of listeners) listener();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

// --- Sending ------------------------------------------------------------------------------------

/** A browser opens six connections to one server. Some have to stay free for everything else. */
const AT_ONCE = 3;
let sending = 0;
const queue: (() => void)[] = [];

async function inTurn<Result>(send: () => Promise<Result>): Promise<Result> {
  if (sending >= AT_ONCE) await new Promise<void>((resolve) => queue.push(resolve));
  sending += 1;
  try {
    return await send();
  } finally {
    sending -= 1;
    queue.shift()?.();
  }
}

/** For somebody else at this computer, who starts with nothing. */
whenForgotten(() => {
  for (const called of underWay.keys()) letGo(called);
  for (const place of lists.keys()) store(place, EMPTY);
});

/** Everything that can be done with the list of one place. */
export function handTo(place: string) {
  const changeAll = (keys: readonly number[], more: Partial<Item>) =>
    store(place, itemsAt(place).map((item) => (keys.includes(item.key) ? Object.assign({}, item, more) : item)));
  const change = (key: number, more: Partial<Item>) => changeAll([key], more);
  const append = (wanted: Pick<Item, "name" | "size" | "how"> & Partial<Item>): number => {
    const items = itemsAt(place);
    const key = wanted.key ?? (items.at(-1)?.key ?? -1) + 1;
    const item: Item = { file: null, sent: 0, problem: null, use: null, quotable: null, showSecrets: false, group: "", replaces: null, ...wanted, key };
    store(place, [...items, item].toSorted((one, other) => one.key - other.key));
    return key;
  };

  const send = async (key: number, file: Blob) => {
    const item = itemsAt(place).find((each) => each.key === key);
    if (!item) return;
    if (file.size > MOST_BYTES) {
      return change(key, { problem: `This is ${sizeWords(file.size)}. Dobby takes up to ${sizeWords(MOST_BYTES)} a file.` });
    }
    const signal = begin(heldAs(place, key));
    held.set(heldAs(place, key), file);
    change(key, { problem: null, sent: 0 });
    try {
      const arrived = await inTurn(() => sendFile(file, { name: item.name, how: item.how, signal, onSent: (sent) => change(key, { sent }) }));
      if (signal.aborted) return forgetFile(arrived.id);
      letGo(heldAs(place, key));
      change(key, { file: arrived });
      for (const with_it of arrived.with_it) receive(with_it, { group: item.name });
    } catch (cause) {
      if (signal.aborted) return;
      // What was refused for what it is would be refused again.
      if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500) letGo(heldAs(place, key));
      change(key, { problem: cause instanceof Error ? cause.message : String(cause) });
    }
  };

  /** Something that Dobby has already, such as an attachment or an earlier result. */
  const receive = (file: FileInfo, more: Partial<Item> = {}) => append({ name: file.name, size: file.size_bytes, how: "uploaded", file, ...more });

  const add = (files: readonly File[], more: Partial<Item> = {}) => {
    const group = files.length > 1 ? `${files.length} files, from ${files[0]!.name}` : "";
    for (const file of files) void send(append({ name: file.name, size: file.size, how: "uploaded", group, ...more }), file);
  };

  const addFolder = async (folder: Folder) => {
    if (!isProject(folder)) return add(folder.files.map(({ file }) => file), { group: folder.name });
    const source = sourceOf(folder);
    const size = source.files.reduce((sum, { file }) => sum + file.size, 0);
    const key = append({ name: `${folder.name}.zip`, size, how: "folder", project: true, leftOut: source.leftOut });
    const signal = begin(heldAs(place, key));
    try {
      const packed = await pack(source);
      if (signal.aborted) return;
      change(key, { size: packed.size });
      await send(key, packed);
    } catch {
      if (!signal.aborted) change(key, { problem: "The browser could not read all of this folder. Add it again." });
    }
  };

  const handOver = (what: PasteKind, called: string | null, text: string, at: PastedAt): number => {
    const taken = itemsAt(place).map((item) => item.name);
    const file = new Blob([text], { type: "text/plain" });
    const key = append({ name: called ? freeName(called, taken) : nameOf(what, text, taken), size: file.size, how: "pasted", what, at });
    void send(key, file);
    return key;
  };

  return {
    receive,
    add,
    addFolder,
    /** A pasted text, as a file named after what it is, and the trace that came with it as another. Returns their keys. */
    paste: ({ file, what, trace }: Paste, at: PastedAt): number[] => {
      const called = trace ? nameInTrace(file, trace) : null;
      const key = handOver(what, called, file, at);
      return trace ? [key, handOver("trace", null, trace, at)] : [key];
    },
    change: changeAll,
    canRetry: (key: number) => held.has(heldAs(place, key)),
    retry: (key: number) => {
      const file = held.get(heldAs(place, key));
      if (file) void send(key, file);
    },
    /** Other words or another name for something pasted. The old file is let go. */
    rewrite: (key: number, name: string, text: string) => {
      const file = new Blob([text], { type: "text/plain" });
      const old = itemsAt(place).find((item) => item.key === key)?.file;
      // Other words may hold other secrets.
      change(key, { name, size: file.size, file: null, showSecrets: false });
      void send(key, file);
      if (old) forgetFile(old.id);
    },
    remove: (key: number) => {
      const items = itemsAt(place);
      letGo(heldAs(place, key));
      const file = items.find((item) => item.key === key)?.file;
      if (file) forgetFile(file.id);
      store(place, items.filter((item) => item.key !== key));
    },
    /** The text of something pasted, character for character. */
    textOf: async (item: Item): Promise<string> => held.get(heldAs(place, item.key))?.text() ?? fetchText(fileUrl(item.file?.id ?? "")),
    /** Resolves once nothing is on its way any more, whether it arrived or not. */
    arrived: () =>
      new Promise<void>((resolve) => {
        const look = () => {
          if (itemsAt(place).some(isOnItsWay)) return;
          listeners.delete(look);
          resolve();
        };
        listeners.add(look);
        look();
      }),
    /** The files stay: a job has them now, or the server drops them by itself. */
    clear: () => {
      for (const { key } of itemsAt(place)) letGo(heldAs(place, key));
      store(place, EMPTY);
    },
  };
}
export type Handing = ReturnType<typeof handTo>;

export function useHanding(place: string): { items: readonly Item[]; hand: Handing } {
  const items = useSyncExternalStore(subscribe, useCallback(() => itemsAt(place), [place]));
  return { items, hand: useMemo(() => handTo(place), [place]) };
}

// --- What the list says -------------------------------------------------------------------------

/** "A", "B" … "Z", "AA". */
export function letterOf(key: number): string {
  const last = String.fromCharCode(65 + (key % 26));
  return key < 26 ? last : letterOf(Math.floor(key / 26) - 1) + last;
}

/** The other way round. */
export const keyOf = (letter: string): number => letter.split("").reduce((sum, each) => sum * 26 + each.charCodeAt(0) - 64, 0) - 1;

/** A zip that somebody packed themselves, once Dobby has looked into it. */
export const isProgram = ({ receipt }: Pick<FileInfo, "receipt">): boolean => receipt.unit === "file";

export const asHanded = ({ name, file, what, project }: Item): Handed => ({
  file: { name, has_look: file?.has_look ?? /\.(?:pp[ts]|pot|do[ct])[xm]$/i.test(name) },
  what,
  project: project || (file !== null && isProgram(file)),
});

/** What it is for as things stand: what the person chose, or what the words suggest. */
export function purposeOf(item: Item, words: string, beside: readonly Item[]): { use: MaterialUse; origin: "default" | "guessed" | "chosen" } {
  if (item.use) return { use: item.use, origin: "chosen" };
  const guess = guessUse(asHanded(item), words, beside.map(asHanded));
  return guess ? { use: guess, origin: "guessed" } : { use: "facts", origin: "default" };
}

/** `lettered` on a new job only: its words name things by the letters on the sheet, so the job must too. */
export function asMaterials(items: readonly Item[], words: string, lettered = false): MaterialIn[] {
  return items.flatMap((item) => {
    if (!item.file) return [];
    const { use, origin } = purposeOf(item, words, items);
    return [
      {
        file_id: item.file.id,
        ...(lettered && { letter: letterOf(item.key) }),
        ...(origin === "chosen" && { use }),
        ...(origin === "guessed" && { guess: use }),
        ...(item.quotable !== null && { quotable: item.quotable }),
        ...(item.showSecrets && { show_secrets: true }),
        ...(item.group && { group: item.group.slice(0, 200) }),
        ...(item.replaces && { replaces: item.replaces }),
      },
    ];
  });
}

export const isOnItsWay = ({ file, problem }: Item): boolean => file === null && problem === null;

/** Why these cannot be sent, or null. Sending again helps some, and an empty file never. */
export function missing(items: readonly Item[]): string | null {
  const failed = items.filter(({ problem }) => problem !== null).map(({ name }) => name);
  if (failed.length === 0) return null;
  return `${list(failed)} did not arrive. ${failed.length === 1 ? "Its row says" : "Their rows say"} what to do.`;
}

/** A picture, or pages that are scans: only a model that sees has anything of it. One that nothing opens is no use to any. */
export const hasToBeSeen = ({ media_type: type, receipt }: Pick<FileInfo, "media_type" | "receipt">): boolean =>
  (type.startsWith("image/") && receipt.missing.length === 0) || receipt.missing.some(({ act }) => act === "look");

