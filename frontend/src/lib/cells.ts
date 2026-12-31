import type { SheetPreview } from "@/api/contract";

// Where things are in a workbook. Rows and columns count from 0 here and from A1 in what people read.

export interface CellPlace {
  /** Index of the sheet. */
  sheet: number;
  row: number;
  column: number;
}

export function columnName(column: number): string {
  let name = "";
  for (let rest = column + 1; rest > 0; rest = Math.floor((rest - 1) / 26)) {
    name = String.fromCharCode(65 + ((rest - 1) % 26)) + name;
  }
  return name;
}

export const cellName = (row: number, column: number): string => `${columnName(column)}${row + 1}`;

function readCell(name: string): Pick<CellPlace, "row" | "column"> {
  const [, letters = "", digits = ""] = /^([A-Z]+)(\d+)$/.exec(name) ?? [];
  const column = Array.from(letters).reduce((sum, letter) => sum * 26 + letter.charCodeAt(0) - 64, 0) - 1;
  return { row: Number(digits) - 1, column };
}

const WITH_SHEET = /(?:'([^'\n]+)'|([\p{L}\p{N}_]+))!([A-Z]{1,3}[1-9]\d{0,6})\b/gu;
const ALONE = /\bcell ([A-Z]{1,3}[1-9]\d{0,6})\b/g;

/**
 * The cells a sentence names: "Costs!D7", "'Running costs'!D7", or "cell D7" next to the name of
 * its sheet. Names of sheets that do not exist are ignored.
 */
export function cellsNamed(words: string, sheets: readonly Pick<SheetPreview, "name">[]): CellPlace[] {
  const found: CellPlace[] = [];
  const add = (sheet: number, name: string) => {
    if (sheet >= 0) found.push({ sheet, ...readCell(name) });
  };
  for (const [, quoted, bare, name] of words.matchAll(WITH_SHEET)) {
    add(sheets.findIndex((each) => each.name === (quoted ?? bare)), name!);
  }
  if (found.length > 0) return found;
  const named = sheets.findIndex((each) => words.includes(each.name));
  for (const [, name] of words.matchAll(ALONE)) add(named < 0 ? 0 : named, name!);
  return found;
}

const RANGE = /^(?:'?(.+?)'?!)?\$?([A-Z]{1,3})\$?([1-9]\d{0,6})(?::\$?([A-Z]{1,3})\$?([1-9]\d{0,6}))?$/u;
/** A whole column marked is no place to look at. */
const MOST_CELLS = 200;

/** The cells of a place as the server names it: "Costs!B4", "'Running costs'!B4:C9", or "B4" in a workbook of one sheet. */
export function cellsAt(place: string, sheets: readonly Pick<SheetPreview, "name">[]): CellPlace[] {
  const [, name, column = "", row = "", toColumn = column, toRow = row] = RANGE.exec(place.trim()) ?? [];
  const sheet = name === undefined ? 0 : sheets.findIndex((each) => each.name === name.replaceAll("''", "'"));
  if (!column || sheet < 0) return [];
  const [from, to] = [readCell(column + row), readCell(toColumn + toRow)];
  const wide = Math.max(1, to.column - from.column + 1);
  const cells = Math.min(MOST_CELLS, wide * Math.max(1, to.row - from.row + 1));
  return Array.from({ length: cells }, (_, at) => ({ sheet, row: from.row + Math.floor(at / wide), column: from.column + (at % wide) }));
}

/** Whether a value lines up on the right, as numbers, amounts and percentages do. */
export function looksLikeNumber(value: string | null | undefined): boolean {
  return value !== null && value !== undefined && /^[-−+(]?\s?[£$€]?\s?\d[\d\s.,]*\s?%?\)?$/.test(value.trim());
}

/**
 * How many cells of a row are drawn. A remark with nothing behind it is written on across the empty
 * ones, as in any spreadsheet: if it widened its own column, the figures would be out of sight.
 */
export function cellsDrawn(row: readonly (string | null)[], columns: number): number {
  const last = row.findLastIndex(Boolean);
  return last >= 0 && row[last]!.length > 24 && !looksLikeNumber(row[last]) ? last + 1 : columns;
}

/** A number among formulas, which will not follow when its inputs change. */
export function isTypedAmongFormulas(sheet: SheetPreview, row: number, column: number): boolean {
  if (sheet.formulas[cellName(row, column)] || !looksLikeNumber(sheet.rows[row]?.[column])) return false;
  return (sheet.rows[row] ?? []).some((_, other) => other !== column && Boolean(sheet.formulas[cellName(row, other)]));
}

/** What the neighbour's formula would be in this cell: "=B2*B3/100" one column on is "=C2*C3/100". */
export function formulaFromNeighbour(sheet: SheetPreview, row: number, column: number): string | null {
  for (const neighbour of [column - 1, column + 1]) {
    const formula = neighbour < 0 ? undefined : sheet.formulas[cellName(row, neighbour)];
    if (!formula) continue;
    return formula.replaceAll(/(\$?)([A-Z]{1,3})(\$?\d+)\b/g, (whole, fixed: string, letters: string, rest: string) =>
      fixed ? whole : `${columnName(readCell(`${letters}1`).column + column - neighbour)}${rest}`,
    );
  }
  return null;
}
