import { useCallback, useState } from "react";

const PREFIX = "dobby draft ";

/**
 * Text a person is writing. It is kept in this tab until it is sent, so that opening another page
 * or reading the page again does not lose it.
 */
export function useDraft(name: string, initial = ""): [string, (words: string) => void, () => void] {
  const key = `${PREFIX}${name}`;
  const [draft, setDraft] = useState(() => ({ key, words: read(key) ?? initial }));
  if (draft.key !== key) setDraft({ key, words: read(key) ?? initial });
  const write = useCallback(
    (words: string) => {
      setDraft({ key, words });
      store(key, words === initial ? null : words);
    },
    [key, initial],
  );
  const clear = useCallback(() => {
    setDraft({ key, words: initial });
    store(key, null);
  }, [key, initial]);
  return [draft.words, write, clear];
}

// Storage can be switched off, or full. The words then last only as long as the page.

function read(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

/** For signing out: the next person at this computer does not find what the last one was writing. */
export function forgetDrafts(): void {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(PREFIX)) sessionStorage.removeItem(key);
  } catch {
    // Storage is off, so nothing was kept.
  }
}

function store(key: string, words: string | null): void {
  try {
    if (words === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, words);
  } catch {
    // The words are still on the page.
  }
}
