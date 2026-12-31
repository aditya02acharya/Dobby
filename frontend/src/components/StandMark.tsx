import type { ReactNode } from "react";
import styles from "./StandMark.module.css";

/** `none` is a line that Dobby does not check. */
export type State = "wrong" | "you" | "now" | "met" | "again" | "written" | "open" | "none";

const TICK = <path d="M4.4 9.4 7.7 12.7 13.7 5.6" />;

const drawn: Record<State, ReactNode> = {
  met: TICK,
  again: TICK,
  wrong: <path d="M5 5 13 13M13 5 5 13" />,
  now: <path d="M1 1H17L1 17Z" />,
  you: (
    <text x="9" y="13.6" textAnchor="middle">
      ?
    </text>
  ),
  written: <path d="M4.6 6.6H13.4M4.6 11.4H10.6" />,
  open: null,
  none: <path d="M4 9H14" />,
};

/** For those who cannot see the mark. Beside the sum its words stand already. */
const words: Record<State, string> = {
  met: "Met",
  again: "Met before a change",
  wrong: "Not met",
  now: "Being worked on",
  you: "With a question",
  written: "Not checked yet",
  open: "Still to come",
  none: "Without a check",
};

/** How one line of what was asked for stands. */
export function StandMark({ state, quiet = false }: { state: State; quiet?: boolean }) {
  return (
    <>
      <svg className={styles.mark} data-state={state} viewBox="0 0 18 18" aria-hidden="true">
        {state !== "none" && <rect x="1" y="1" width="16" height="16" />}
        {drawn[state]}
      </svg>
      {!quiet && <span className="visually-hidden">{`${words[state]}: `}</span>}
    </>
  );
}
