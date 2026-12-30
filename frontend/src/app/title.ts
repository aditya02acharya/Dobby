import { useEffect, useSyncExternalStore } from "react";

let title = "Dobby";
let waiting = 0;
const listeners = new Set<() => void>();

function write(): void {
  document.title = waiting > 0 ? `(${waiting}) ${title}` : title;
  for (const listener of listeners) listener();
}

/** Names the page in the browser's tab and for screen readers: "Depot charging options, Dobby". */
export function useTitle(words: string): void {
  useEffect(() => {
    title = words ? `${words}, Dobby` : "Dobby";
    write();
  }, [words]);
}

/** Puts the number of things waiting for the person before the title, for when the tab is hidden. */
export function useWaitingCount(count: number): void {
  useEffect(() => {
    waiting = count;
    write();
  }, [count]);
}

/** The name of the current page, for telling screen readers that it has changed. */
export function usePageTitle(): string {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => title,
  );
}
