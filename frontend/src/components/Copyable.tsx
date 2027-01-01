import type { RefObject } from "react";
import { useId, useRef, useState } from "react";
import { copyText } from "@/lib/clipboard";
import { TextButton } from "./Button";
import styles from "./Copyable.module.css";

export interface CopyableProps {
  /** "The address" */
  label: string;
  text: string;
}

/** Copies words, or selects them where they stand when the browser does not allow it. Then what came of it. */
export function useCopying(text: string, shown: RefObject<HTMLElement | null>): { said: string; copy: () => void } {
  const [said, setSaid] = useState("");
  const copy = async () => {
    if (await copyText(text)) return setSaid("Copied");
    if (shown.current) getSelection()?.selectAllChildren(shown.current);
    setSaid("Selected. Copy it with your keyboard.");
  };
  return { said, copy: () => void copy() };
}

/** Exact text to take somewhere else. */
export function Copyable({ label, text }: CopyableProps) {
  const id = useId();
  const code = useRef<HTMLElement>(null);
  const { said, copy } = useCopying(text, code);

  return (
    <div className={styles.copyable}>
      <p className={styles.head}>
        <strong id={id}>{label}</strong>
        <span role="status" className="quiet small">
          {said}
        </span>
        <TextButton className="small" aria-describedby={id} onClick={copy}>
          Copy
        </TextButton>
      </p>
      <pre className={styles.text}>
        <code ref={code}>{text}</code>
      </pre>
    </div>
  );
}
