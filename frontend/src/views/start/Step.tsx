import type { ReactNode } from "react";
import { useEffect, useRef } from "react";
import styles from "./StartView.module.css";

export interface StepProps {
  /** Leave it out for one that is done. */
  number?: number;
  title: string;
  /** Its turn has not come yet. */
  waiting?: boolean;
  /** Takes the focus when it appears, because what had it is gone. */
  takesFocus?: boolean;
  children: ReactNode;
}

export function Step({ number, title, waiting = false, takesFocus = false, children }: StepProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (takesFocus) heading.current?.focus();
  }, [takesFocus]);
  return (
    <section className={styles.step} data-waiting={waiting || undefined}>
      <span className={styles.number} aria-hidden="true">
        {number ?? (
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2.5">
            <path d="m2.5 9.5 4.5 4.5 8.5-10" />
          </svg>
        )}
      </span>
      <div className={styles.body}>
        <h2 ref={heading} tabIndex={takesFocus ? -1 : undefined}>
          {title}
        </h2>
        {children}
      </div>
    </section>
  );
}
