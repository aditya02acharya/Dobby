import { looksLikeNumber } from "@/lib/cells";
import styles from "./Why.module.css";

export interface TableRows {
  head: string[];
  rows: string[][];
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replaceAll(String.raw`\|`, "|").replaceAll(/\*\*|`/g, ""));

/** Reads the small Markdown tables that checks write. */
export function readTable(markdown: string): TableRows {
  const lines = markdown.split("\n").filter((line) => line.includes("|"));
  const [head = [], ...rest] = lines.map(cells);
  return { head, rows: rest.filter((row) => !row.every((cell) => /^:?-+:?$/.test(cell))) };
}

/** Rows of an "expected and actual" table that do not agree, which is what failed the check. */
export function differs(row: readonly string[]): boolean {
  const [, expected, actual, ...rest] = row;
  return rest.length === 0 && expected !== undefined && actual !== undefined && expected !== actual;
}

export function ProofTable({ markdown }: { markdown: string }) {
  const { head, rows } = readTable(markdown);
  const numeric = head.map((_, column) => column > 0 && rows.length > 0 && rows.every((row) => looksLikeNumber(row[column])));
  const compares = head.length === 3 && /expected|should/i.test(head[1] ?? "");
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          {head.map((cell, column) =>
            // oxlint-disable-next-line react/no-array-index-key -- a cell is its place
            cell ? <th key={column} scope="col" data-number={numeric[column] || undefined}>{cell}</th> : <td key={column} aria-hidden="true" />,
          )}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.join("|")} data-differs={(compares && differs(row)) || undefined}>
            {row.map((cell, column) =>
              column === 0 ? (
                // oxlint-disable-next-line react/no-array-index-key -- a cell is its place
                <th key={column} scope="row">{cell}</th>
              ) : (
                // oxlint-disable-next-line react/no-array-index-key -- a cell is its place
                <td key={column} data-number={numeric[column] || undefined}>{cell}</td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
