import styles from "./Provider.module.css";
import type { Step } from "./trial";

/** What was tested, one line for each, in the order in which it was. */
export function Steps({ steps }: { steps: readonly Step[] }) {
  return (
    <ul className={styles.steps}>
      {steps.map(({ works, words }) => (
        <li key={words} data-works={works}>
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <path d={works ? "m2 7.5 3.5 3.5 6.5-8" : "M7 2v6.5M7 11v1.5"} />
          </svg>
          <span>
            {!works && <strong>Does not work. </strong>}
            {words}
          </span>
        </li>
      ))}
    </ul>
  );
}
