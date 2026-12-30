import { useEffect, useRef, useState } from "react";

/** Long enough that a word is not searched for letter by letter. */
const PAUSE = 250;

/**
 * What a person types into a search line whose words are kept in the address. The line shows each
 * letter at once, and the address follows a moment later: a line drawn from the address itself
 * would lag behind, lose letters and move the caret.
 */
export function useSearchText(value: string, onChange: (words: string) => void): [string, (text: string) => void] {
  const [text, setText] = useState(value);
  const [sent, setSent] = useState(value);
  const change = useRef(onChange);
  useEffect(() => {
    change.current = onChange;
  });

  // The address changed without this line, for example through Back or "Show all".
  if (value !== sent) {
    setSent(value);
    setText(value);
  }

  useEffect(() => {
    const words = text.trim();
    if (words === sent) return undefined;
    const timer = setTimeout(() => {
      setSent(words);
      change.current(words);
    }, PAUSE);
    return () => clearTimeout(timer);
  }, [text, sent]);

  return [text, setText];
}
