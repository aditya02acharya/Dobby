import { useEffect, useRef, useState } from "react";
import type { Check, DeliverableContent } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Becomes, Note } from "@/components/ManuscriptSpots";
import { Sheet } from "@/components/Sheet";
import type { CellPlace } from "@/lib/cells";
import { cellName, cellsAt, cellsDrawn, cellsNamed, columnName, formulaFromNeighbour, isTypedAmongFormulas, looksLikeNumber } from "@/lib/cells";
import { useDeciding } from "../digest/deciding";
import { placesIn } from "../digest/spots";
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
  const { job, search, ended, go, open, mayAct, instruct } = useProof();
  const { digest, isPlain, looks, went } = useDeciding();
  const failed = isPlain || !ended ? job.checks.filter((check) => check.status === "failed" && check.deliverable_id === content.deliverable_id) : [];
  const bad: BadCell[] = failed.flatMap((check) => cellsNamed(check.summary, content.sheet).map((place) => Object.assign(place, { check })));
  const marked = placesIn(digest, content).flatMap(({ key, spot }) => cellsAt(spot.cells, content.sheet).map((place) => Object.assign(place, { key, look: looks.get(key) ?? {} })));
  // Whoever is brought to a cell, or asked about one, sees its sheet. Then one that is wrong comes first.
  const first = marked.find(({ key }) => key === went) ?? marked.find(({ look }) => look.lit) ?? marked.find(({ look }) => look.wrong) ?? bad[0];
  const index = Math.min(Math.max(0, (search.page ?? (first?.sheet ?? 0) + 1) - 1), content.sheet.length - 1);
  const sheet = content.sheet[index];
  const here = bad.filter((cell) => cell.sheet === index);
  const [at, setAt] = useState<{ sheet: number; row: number; column: number; went: string | null } | null>(null);
  const grid = useRef<HTMLTableElement>(null);
  const moved = useRef(false);

  // Cells that are only asked about may be far down, and one that nobody chose would be named over other rows.
  const brought = first?.sheet === index && !("look" in first && first.look.lit && first.key !== went) ? first : null;
  const picked = at?.sheet === index && !(brought && at.went !== went) ? at : brought;
  /** Where the keyboard comes in. Nothing is said about a cell that nobody picked. */
  const chosen = picked ?? { row: 0, column: 0 };
  useEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    grid.current?.querySelector<HTMLElement>("[tabindex='0']")?.focus();
  });

  if (!sheet) return null;
  const columns = Math.max(...sheet.rows.map((row) => row.length), 1);
  const choose = (row: number, column: number) => {
    setAt({ sheet: index, row, column, went });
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
    setAt({ sheet: index, row, column: Math.min(Math.max(0, chosen.column + step[1]!), last), went });
  };
  const checkAt = (row: number, column: number) => here.find((cell) => cell.row === row && cell.column === column)?.check;
  const marksAt = (row: number, column: number) => marked.filter((cell) => cell.sheet === index && cell.row === row && cell.column === column);

  // A table for another program has none.
  const hasFormulas = Object.keys(sheet.formulas).length > 0;
  const hint = hasFormulas ? `Press a cell to see its formula${mayAct ? ", or to correct it" : ""}.` : mayAct && "Press a cell to correct it.";

  const named = cellName(chosen.row, chosen.column);
  const correct = () =>
    instruct({
      deliverableId: content.deliverable_id,
      places: [{ kind: "cells", cells: `${sheet.name}!${named}`.slice(-200), words: `Cell ${named} of ${sheet.name}`.slice(0, 500) }],
    });

  return (
    <Sheet className={styles.workbook}>
      {content.sheet.length > 1 && (
        <nav className={styles.sheets} aria-label="Sheets">
          {content.sheet.map((each, number) => (
            <button key={each.name} type="button" aria-pressed={number === index} onClick={() => go({ page: number + 1 })}>
              {each.name}
            </button>
          ))}
        </nav>
      )}
      <div className={styles.head}>
      <p className={picked ? styles.formula : styles.hint} aria-live="polite">
        {picked ? (
          <>
            <b>{named}</b>
            <CellWords content={content} index={index} row={chosen.row} column={chosen.column} failed={checkAt(chosen.row, chosen.column) !== undefined || marksAt(chosen.row, chosen.column).some(({ look }) => look.wrong)} />
          </>
        ) : (
          hint
        )}
      </p>
      {picked && mayAct && <TextButton onClick={correct}>Correct it</TextButton>}
      </div>
      {picked && marksAt(chosen.row, chosen.column).map(
        ({ key, look }) =>
          look.note && (
            <div key={key} className={styles.note}>
              <Note look={look} />
            </div>
          ),
      )}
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
                    const marks = marksAt(rowIndex, column);
                    const drawnAs = marks.find(({ look }) => look.becomes || look.adds)?.look;
                    const isWrong = check !== undefined || marks.some(({ look }) => look.wrong);
                    const isHere = chosen.row === rowIndex && chosen.column === column;
                    return (
                      // oxlint-disable-next-line jsx-a11y/click-events-have-key-events -- the grid listens for keys
                      <td
                        key={columnName(column)}
                        tabIndex={isHere ? 0 : -1}
                        aria-selected={isHere && picked !== null}
                        data-bad={isWrong ? "" : undefined}
                        data-lit={marks.some(({ look }) => look.lit) || undefined}
                        data-spot={marks.map(({ key }) => key).join(" ") || undefined}
                        data-number={looksLikeNumber(row[column]) || undefined}
                        colSpan={column === drawn - 1 ? columns - column : undefined}
                        onFocus={() => !picked && setAt({ sheet: index, row: rowIndex, column, went })}
                        onClick={() => choose(rowIndex, column)}
                      >
                        {drawnAs?.becomes ? <del>{row[column] ?? ""}</del> : (row[column] ?? "")}
                        {drawnAs && <Becomes look={drawnAs} />}
                        {isWrong && <span className="visually-hidden">{check ? `, failed: ${check.name}` : ", wrong"}</span>}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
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
