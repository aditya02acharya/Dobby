import { useSyncExternalStore } from "react";

// `N` starts a new job. A key that acts by itself gets in the way of people who steer their computer
// by voice, or whose hands slip, so it can be switched off.

const KEY = "dobby-new-job-key";
const listeners = new Set<() => void>();
let on = read();

function read(): boolean {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

export function setNewJobKey(next: boolean): void {
  on = next;
  try {
    if (next) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, "off");
  } catch {
    // Storage can be blocked. The choice then lasts until the page is closed.
  }
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Whether the key does anything. */
export function useNewJobKeyChoice(): boolean {
  return useSyncExternalStore(subscribe, () => on);
}
