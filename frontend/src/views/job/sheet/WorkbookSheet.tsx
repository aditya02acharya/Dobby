import { useEffect, useRef, useState } from "react";
import type { Check, DeliverableContent } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import type { CellPlace } from "@/lib/cells";
import { cellName, cellsDrawn, cellsNamed, columnName, formulaFromNeighbour, isTypedAmongFormulas, looksLikeNumber } from "@/lib/cells";
import { useProof } from "../proof";
import styles from "./Workbook.module.css";

export interface WorkbookSheetProps {
  content: DeliverableContent;
}

interface BadCell extends CellPlace {
  check: Check;
}

/** A workbook as a grid, with the formula behind the chosen cell and the cells a failed check names. */
export function WorkbookSheet({ content }: WorkbookSheetProps) {
  const { job, search, go, open, mayAct, instruct } = useProof();
  const failed = job.checks.filter((check) => check.status === "failed" && check.deliverable_id === content.deliverable_id);
  const bad: BadCell[] = [];
  for (const check of failed) for (const place of cellsNamed(check.summary, content.sheet)) bad.push({ ...place, check });
  const index = Math.min(Math.max(0, (search.page ?? (bad[0]?.sheet ?? 0) + 1) - 1), content.sheet.length - 1);
  const sheet = content.sheet[index];
  const here = bad.filter((cell) => cell.sheet === index);
  const [at, setAt] = useState<{ sheet: number; row: number; column: number } | null>(null);
  const grid = useRef<HTMLTableElement>(null);
  const moved = useRef(false);

  const chosen = at?.sheet === index ? at : (here[0] ?? { row: 0, column: 0 });
  useEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    grid.current?.querySelector<HTMLElement>("[tabindex='0']")?.focus();
  });

  if (!sheet) return null;
  const columns = Math.max(...sheet.rows.map((row) => row.length), 1);
  const choose = (row: number, column: number) => {
    setAt({ sheet: index, row, column });
    const failing = here.find((cell) => cell.row === row && cell.column === column);
    if (failing) {
      go({ check: failing.check.id, claim: undefined });
      open("evidence");
    }
  };
  const onKeyDown = (event: React.KeyboardEvent) => {
    const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[event.key];
    if (!step) return;
    event.preventDefault();
    moved.current = true;
    const row = Math.min(Math.max(0, chosen.row + step[0]!), sheet.rows.length - 1);
    const last = cellsDrawn(sheet.rows[row] ?? [], columns) - 1;
    setAt({ sheet: index, row, column: Math.min(Math.max(0, chosen.column + step[1]!), last) });
  };
  const checkAt = (row: number, column: number) => here.find((cell) => cell.row === row && cell.column === column)?.check;

  const named = cellName(chosen.row, chosen.column);
  const correct = () =>
    instruct({
      deliverableId: content.deliverable_id,
      places: [{ kind: "cells", cells: `${sheet.name}!${named}`.slice(-200), words: `Cell ${named} of ${sheet.name}`.slice(0, 500) }],
    });

  return (
    <Sheet className={styles.workbook}>
      <div className={styles.head}>
      <p className={styles.formula} aria-live="polite">
        <b>{named}</b>
        <CellWords content={content} index={index} row={chosen.row} column={chosen.column} failed={checkAt(chosen.row, chosen.column) !== undefined} />
      </p>
      {mayAct && <TextButton onClick={correct}>Correct it</TextButton>}
      </div>
      <div className={styles.scroll}>
        {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-element-to-interactive-role -- its cells are moved through with the arrow keys */}
        <table ref={grid} role="grid" className={styles.grid} aria-label={`${sheet.name}. Move with the arrow keys.`} onKeyDown={onKeyDown}>
          <thead>
            <tr>
              <td aria-hidden="true" />
              {Array.from({ length: columns }, (_, column) => (
                <th key={columnName(column)} scope="col">
                  {columnName(column)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {sheet.rows.map((row, rowIndex) => {
              const drawn = cellsDrawn(row, columns);
              return (
                // oxlint-disable-next-line react/no-array-index-key -- a row is its number
                <tr key={rowIndex}>
                  <th scope="row">{rowIndex + 1}</th>
                  {Array.from({ length: drawn }, (_, column) => {
                    const check = checkAt(rowIndex, column);
                    const isChosen = chosen.row === rowIndex && chosen.column === column;
                    return (
                      // oxlint-disable-next-line jsx-a11y/click-events-have-key-events -- the grid listens for keys
                      <td
                        key={columnName(column)}
                        tabIndex={isChosen ? 0 : -1}
                        aria-selected={isChosen}
                        data-bad={check ? "" : undefined}
                        data-number={looksLikeNumber(row[column]) || undefined}
                        colSpan={column === drawn - 1 ? columns - column : undefined}
                        onClick={() => choose(rowIndex, column)}
                      >
                        {row[column] ?? ""}
                        {check && <span className="visually-hidden">, failed: {check.name}</span>}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {content.sheet.length > 1 && (
        <nav className={styles.sheets} aria-label="Sheets">
          {content.sheet.map((each, number) => (
            <button key={each.name} type="button" aria-pressed={number === index} onClick={() => go({ page: number + 1 })}>
              {each.name}
            </button>
          ))}
        </nav>
      )}
      {sheet.truncated && <p className={styles.cut}>This is the top left part. The download has all of it.</p>}
    </Sheet>
  );
}

function CellWords({ content, index, row, column, failed }: { content: DeliverableContent; index: number; row: number; column: number; failed: boolean }) {
  const sheet = content.sheet[index]!;
  const formula = sheet.formulas[cellName(row, column)];
  const value = sheet.rows[row]?.[column] ?? "";
  if (!failed || !isTypedAmongFormulas(sheet, row, column)) return <span>{formula ?? (value || "Empty")}</span>;
  const like = formulaFromNeighbour(sheet, row, column);
  return (
    <span>
      {value} <em>{like ? `a typed number. Its neighbour’s formula here would be ${like}` : "a typed number, not a formula"}</em>
    </span>
  );
}
