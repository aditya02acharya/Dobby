import type { CSSProperties } from "react";
import type { Row } from "./rates";
import { rangeWords } from "./rates";
import styles from "./Record.module.css";

const TICKS = [0, 50, 100];

/**
 * Rates on one scale from 0 to 100%: a dot for what was counted, and a line for where the true rate
 * probably lies.
 */
export function Intervals({ rows }: { rows: readonly Row[] }) {
  return (
    <table className={styles.intervals} aria-label="Jobs that were complete and right">
      <thead>
        <tr>
          <th scope="col">Work</th>
          <th scope="col">
            <span className="visually-hidden">Likely range of the rate</span>
            <span className={styles.scale} aria-hidden="true">
              {TICKS.map((tick) => (
                <span key={tick} style={{ insetInlineStart: `${tick}%` }}>
                  {tick}%
                </span>
              ))}
            </span>
          </th>
          <th scope="col">Right</th>
          <th scope="col">Likely range</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, within, rate }) => {
          return (
            <tr key={rate.label} data-within={within || undefined}>
              <th scope="row">{name}</th>
              <td>
                <span
                  className={styles.plot}
                  role="img"
                  aria-label={rangeWords(rate) ?? undefined}
                  style={{ "--low": rate.low, "--high": rate.high, "--rate": rate.successes / rate.total } as CSSProperties}
                />
              </td>
              <td>
                {rate.successes} of {rate.total}
              </td>
              <td>{rangeWords(rate)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
