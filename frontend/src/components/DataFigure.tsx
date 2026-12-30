import type { ReactNode } from "react";
import type { DataBlock, DataCell } from "@/lib/manuscript/data";
import { readData } from "@/lib/manuscript/data";
import styles from "./Manuscript.module.css";
import { ClaimMarker, ClaimWords } from "./ManuscriptClaims";
import { Wide } from "./Wide";

/**
 * Data in a manuscript, as a table. For a chart each number also has a bar, so that it reads as a
 * chart and still shows every figure with its evidence. The finished file has the real chart: see
 * the pictures of its pages.
 */
export function DataFigure({ kind, source }: { kind: "chart" | "table"; source: string }) {
  const data = readData(source);
  const longest = kind === "chart" ? longestBar(data) : null;
  return (
    <figure className={styles.figure}>
      {data.title && (
        <figcaption>
          {data.title} {data.unit && <span>({data.unit})</span>}
        </figcaption>
      )}
      <Wide label={data.title || "Table"}>
        <table className={longest === null ? undefined : styles.bars}>
          <thead>
            <tr>
              {data.head.map((cell, column) => (
                // oxlint-disable-next-line react/no-array-index-key -- a cell is its place
                <Cell key={column} cell={cell} heading />
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row, index) => (
              // oxlint-disable-next-line react/no-array-index-key -- rows never move
              <tr key={index}>
                {row.map((cell, column) => (
                  // oxlint-disable-next-line react/no-array-index-key -- a cell is its place
                  <Cell key={column} cell={cell}>
                    {longest !== null && column > 0 && cell.value !== null && (
                      <span className={styles.bar} style={{ width: `${(cell.value / longest) * 100}%` }} aria-hidden="true" />
                    )}
                  </Cell>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Wide>
      {data.source && (
        <p className={styles.source}>
          <Words cell={data.source} />
        </p>
      )}
    </figure>
  );
}

function Cell({ cell, heading = false, children }: { cell: DataCell; heading?: boolean; children?: ReactNode }) {
  if (heading && cell.text) {
    return (
      <th scope="col">
        <Words cell={cell} />
      </th>
    );
  }
  return (
    <td>
      <Words cell={cell} />
      {children}
    </td>
  );
}

function Words({ cell }: { cell: DataCell }) {
  if (cell.claims.length === 0) return cell.text;
  return (
    <>
      {cell.text && <ClaimWords claims={cell.claims.join(" ")}>{cell.text}</ClaimWords>}
      {cell.claims.map((claim) => (
        <ClaimMarker key={claim} claim={claim} />
      ))}
    </>
  );
}

/** Bars share one scale, from zero. There are none when a value is below it. */
function longestBar(data: DataBlock): number | null {
  const values = data.rows.flatMap((row) => row.slice(1).map((cell) => cell.value ?? 0));
  const longest = Math.max(0, ...values);
  return longest > 0 && values.every((value) => value >= 0) ? longest : null;
}
