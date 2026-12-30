import { useEffect, useRef, useState } from "react";
import styles from "./ArchiveView.module.css";

/** Long enough that a word is not searched for letter by letter. */
const PAUSE = 250;

/** One large line to write in. It searches as the person writes. */
export function SearchLine({ value, onChange }: { value: string; onChange: (words: string) => void }) {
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

  return (
    <input
      type="search"
      className={styles.search}
      aria-label="Search past jobs"
      placeholder="Words in the job or its result"
      value={text}
      onChange={(event) => setText(event.target.value)}
    />
  );
}
