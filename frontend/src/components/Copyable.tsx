import { useId, useRef, useState } from "react";
import { TextButton } from "./Button";
import styles from "./Copyable.module.css";

export interface CopyableProps {
  /** "The address" */
  label: string;
  text: string;
}

/** Exact text to take somewhere else. */
export function Copyable({ label, text }: CopyableProps) {
  const id = useId();
  const code = useRef<HTMLElement>(null);
  const [said, setSaid] = useState("");

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setSaid("Copied");
    } catch {
      // Browsers refuse when Dobby is opened by plain http from another computer.
      if (code.current) getSelection()?.selectAllChildren(code.current);
      setSaid("Selected. Copy it with your keyboard.");
    }
  };

  return (
    <div className={styles.copyable}>
      <p className={styles.head}>
        <strong id={id}>{label}</strong>
        <span role="status" className="quiet small">
          {said}
        </span>
        <TextButton className="small" aria-describedby={id} onClick={() => void copy()}>
          Copy
        </TextButton>
      </p>
      <pre className={styles.text}>
        <code ref={code}>{text}</code>
      </pre>
    </div>
  );
}
