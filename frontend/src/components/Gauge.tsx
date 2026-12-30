import styles from "./Gauge.module.css";

export interface GaugeProps {
  /** Percentages from 0 to 100. */
  used: number;
  /** Committed but not final, such as money held for calls in flight. Drawn hatched. */
  held?: number;
}

/** A bar without words of its own. It is hidden from screen readers, so say the numbers beside it. */
export function Gauge({ used, held = 0 }: GaugeProps) {
  return (
    <span className={styles.gauge} aria-hidden="true">
      <span className={styles.used} style={{ width: `${used}%` }} />
      {held > 0 && <span className={styles.held} style={{ width: `${Math.min(held, 100 - used)}%` }} />}
    </span>
  );
}

/** Work held up by a decision. Say what is held up beside it. */
export function Hatching() {
  return <i className={styles.hatching} aria-hidden="true" />;
}
