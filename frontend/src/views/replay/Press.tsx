import type { ReactNode } from "react";
import styles from "./Course.module.css";

export interface Pressing {
  at: number | undefined;
  choose: (seq: number | undefined) => void;
}

/** Something in the course that opens its entry of the record under its stage. */
export function Press({ seq, at, choose, children, className }: Pressing & { seq: number; children: ReactNode; className?: string | undefined }) {
  return (
    <button type="button" className={[styles.press, className].filter(Boolean).join(" ")} aria-expanded={seq === at} onClick={() => choose(seq === at ? undefined : seq)}>
      {children}
    </button>
  );
}
