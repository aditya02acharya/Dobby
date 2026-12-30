import type { CSSProperties } from "react";
import type { Row } from "./rates";
import { rangeWords } from "./rates";
import styles from "./Record.module.css";

const TICKS = [0, 50, 100];

/**
 * Rates on one scale from 0 to 100%: a dot for what was counted, and a line for where the true rate
 * probably lies. Too few results get no dot, because its place would mean nothing.
 */
export function Intervals({ label, of, counted, rows }: { label: string; of: string; counted: string; rows: readonly Row[] }) {
  return (
    <table className={styles.intervals} aria-label={label}>
      <thead>
        <tr>
          <th scope="col">{of}</th>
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
          <th scope="col">{counted}</th>
          <th scope="col">Likely range</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ name, within, rate }) => {
          const range = rangeWords(rate);
          return (
            <tr key={rate.label} data-within={within || undefined}>
              <th scope="row">{name}</th>
              <td>
                {range ? (
                  <span
                    className={styles.plot}
                    aria-hidden="true"
                    style={{ "--low": rate.low, "--high": rate.high, "--rate": rate.successes / rate.total } as CSSProperties}
                  />
                ) : (
                  <span className={styles.unknown}>Too little evidence</span>
                )}
              </td>
              <td>
                {rate.successes} of {rate.total}
              </td>
              <td>{range ?? <span className="visually-hidden">None</span>}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
