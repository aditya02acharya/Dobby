// Charts and tables that an agent writes as data inside Markdown. backend/dobby/deliverables/charts.py
// has the format: settings first, one to a line, then comma-separated rows with a heading.

import { MARKER } from "./marks";

export interface DataCell {
  text: string;
  /** Claims whose markers followed the text. */
  claims: number[];
  /** Null when the text is not a number. */
  value: number | null;
}

export interface DataBlock {
  title: string;
  unit: string;
  source: DataCell | null;
  head: DataCell[];
  rows: DataCell[][];
}

const SETTING = /^\s*(type|title|unit|source|note)\s*:\s*(.*)$/i;

export function readData(source: string): DataBlock {
  const settings = new Map<string, string>();
  const lines: string[] = [];
  for (const line of source.split("\n")) {
    const setting = lines.length === 0 ? SETTING.exec(line) : null;
    if (setting) settings.set(setting[1]!.toLowerCase(), setting[2]!.trim());
    else if (line.trim()) lines.push(line);
  }
  const [head = [], ...rows] = lines.map((line) => splitRow(line).map(readCell));
  const note = settings.get("source") || settings.get("note");
  return {
    title: settings.get("title") ?? "",
    unit: settings.get("unit") ?? "",
    source: note ? readCell(note) : null,
    head,
    rows,
  };
}

/** Commas separate, except inside quotation marks, where two of those stand for one. */
function splitRow(line: string): string[] {
  const cells = Array.from(line.matchAll(/(?:^|,)\s*(?:"((?:[^"]|"")*)"([^,]*)|([^,]*))/g), ([, quoted, rest, plain]) =>
    quoted === undefined ? (plain ?? "") : quoted.replaceAll('""', '"') + (rest ?? ""),
  );
  return cells.map((cell) => cell.trim());
}

function readCell(raw: string): DataCell {
  const text = raw.replace(MARKER, "").trim();
  const digits = text.replace(/[\s\u00a0\u202f',]/g, "").replace("−", "-");
  const number = /[-+]?\d+(?:\.\d+)?/.exec(digits);
  return {
    text,
    claims: Array.from(raw.matchAll(MARKER), (match) => Number(match[1])),
    value: number ? Number(number[0]) : null,
  };
}
