import type { ReactNode } from "react";
import { TextButton } from "./Button";
import styles from "./Said.module.css";

// What came of something the person did, printed where they did it. There are no toasts: a message
// that leaves by itself is one that can be missed.

/** "Confirmed. Clause 5 is now yours, not an assumption." Read out by screen readers. */
export function Said({ children }: { children: ReactNode }) {
  return (
    <p className={styles.said} role="status">
      {children}
    </p>
  );
}

export interface ProblemProps {
  /** An `ApiError` carries the server's own sentence, which says what to do next. */
  error: Error;
  onRetry?: (() => void) | undefined;
}

/** Something that did not work. It is not red, because red is a failed check. */
export function Problem({ error, onRetry }: ProblemProps) {
  return (
    <div className={styles.problem} role="alert">
      <p>{error.message}</p>
      {onRetry && <TextButton onClick={onRetry}>Try again</TextButton>}
    </div>
  );
}

export interface ActionResult {
  isPending: boolean;
  isSuccess: boolean;
  error: Error | null;
}

/** For a mutation: nothing, then "Sending", then what came of it. */
export function Result({ of, done, pending = "Sending" }: { of: ActionResult; done?: ReactNode; pending?: string }) {
  if (of.error) return <Problem error={of.error} />;
  if (of.isPending) return <Said>{pending}</Said>;
  return of.isSuccess && done ? <Said>{done}</Said> : null;
}
