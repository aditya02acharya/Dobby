import type { KeyboardEvent } from "react";

/** Ctrl+Z, or Command+Z. */
export const isUndo = (event: KeyboardEvent): boolean =>
  event.key.toLowerCase() === "z" && (event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey;
