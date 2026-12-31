import { useMemo } from "react";
import type { Deliverable, DiffPart, SheetPreview } from "@/api/contract";
import { downloadUrl, pageUrl, useDeliverableContent, useVersionDiff } from "@/api/deliverables";
import { looksLikeNumber } from "@/lib/cells";
import { count } from "@/lib/time";
import { shapesOf } from "../job/sheet/shape";
import styles from "./Course.module.css";
import { few } from "./fold";
import type { Line } from "./lines";
import { changedIn, linesOf, onlyOf, readable, sizeOf } from "./lines";
import { useSeen } from "./useSeen";

/** Lines of a change, and of a beginning. */
const MOST_LINES = 5;
const BEGINNING = 2;
/** The corner of a workbook that stands for it. */
const ROWS = 4;
const COLUMNS = 4;

interface CuttingProps {
  job: string;
  file: Deliverable;
  number: number;
  /** The version it is held against. 0: there is none, or it is the file that somebody handed over. */
  before: number;
  /** An earlier number where several versions are told as this one. */
  first: number;
  isFolded: boolean;
}

/** An earlier version with the same content. */
const twinOf = ({ versions }: Deliverable, { number, sha256 }: Deliverable["versions"][number]) => versions.findLast((each) => each.number < number && sha256 !== "" && each.sha256 === sha256);

/** A version by its cutting. One that only brought back an earlier one says so, after what had been tried in between. */
export function Cutting({ first, ...drawing }: CuttingProps) {
  const { file, number } = drawing;
  const version = file.versions.find((each) => each.number === number);
  const twin = version && twinOf(file, version);
  if (!twin) return <Drawing {...drawing} />;
  const tried = file.versions.findLast((each) => each.number >= first && each.number < number && !twinOf(file, each));
  return (
    <>
      {tried && <Drawing {...drawing} number={tried.number} />}
      <span className={styles.label}>{`${first === number ? "The same" : `Version ${number} is the same`} as version ${twin.number}`}</span>
    </>
  );
}

/** What shows a version best: its beginning when it is the first, and otherwise what changed. */
function Drawing({ job, file, number, before, isFolded }: Omit<CuttingProps, "first">) {
  const [ref, seen] = useSeen<HTMLSpanElement>();
  const version = file.versions.find((each) => each.number === number);
  const isPicture = file.media_type.startsWith("image/");
  const isAgainst = !isPicture && (before > 0 || file.base !== null);
  const wanted = seen && !isPicture;
  const content = useDeliverableContent(job, wanted && !isAgainst ? file.id : undefined, number);
  const diff = useVersionDiff(job, file.id, number, wanted && isAgainst ? before : undefined);
  const shape = isPicture ? "pages" : content.data && shapesOf(file, version, content.data)[0];
  const text = shape === "text" || shape === "code" ? content.data?.text : null;
  const parts = useMemo<readonly DiffPart[]>(() => (isAgainst ? (diff.data?.parts ?? []) : text ? [{ kind: "same", before: text, after: text }] : []), [isAgainst, diff.data, text]);
  const isCode = file.kind === "software";
  const lines = useMemo(() => linesOf(parts, isCode), [parts, isCode]);
  const changed = lines.filter(({ isChanged }) => isChanged);

  if (!seen || content.isLoading || diff.isLoading) return <span className={styles.sheet} ref={ref} />;
  if (shape === "workbook") return <Corner sheets={content.data!.sheet} />;
  if (lines.length === 0 || (isAgainst && changed.length === 0)) {
    const note = isAgainst && diff.data?.note && <span className={styles.label}>{diff.data.note}</span>;
    // White is only for the work itself.
    if (!isPicture && !version?.page_count) return note || <span className={styles.label}><bdi>{file.filename}</bdi></span>;
    return (
      <>
        <span className={styles.page} data-whole={isPicture || undefined}>
          <img src={isPicture ? downloadUrl(job, file.id, number) : pageUrl(job, file.id, number, 1)} alt="" />
        </span>
        {note || <First of={version?.page_count ?? 0} what={file.kind === "slides" ? "slide" : "page"} />}
      </>
    );
  }
  const isWhole = lines.length <= MOST_LINES && !isFolded;
  // Of many changes those that say what is there now, and what went only where there is room.
  const cut = () => few(changedIn(lines, isCode && !isFolded), (line) => line.isChanged && onlyOf(line) !== "removed", isFolded ? BEGINNING : MOST_LINES);
  const shown = isWhole ? lines : isAgainst ? cut() : lines.slice(0, BEGINNING);
  return (
    <>
      <span className={styles.sheet} data-code={isCode || undefined}>
        {shown.map((line, index) => (
          // oxlint-disable-next-line react/no-array-index-key -- lines of one version never move
          <Row key={index} line={line} isCode={isCode} isTitle={!isCode && line.number === 1 && /^#\s/.test(line.spans[0]?.text ?? "")} />
        ))}
      </span>
      {!isWhole && !isFolded && <span className={styles.label}>{sizeWords(lines, unitOf(file))}</span>}
    </>
  );
}

const written = (sheet: SheetPreview | undefined) => sheet?.rows.filter((row) => row.some(Boolean)) ?? [];

/** The upper left of a workbook, which says what it is about. */
function Corner({ sheets }: { sheets: readonly SheetPreview[] }) {
  const first = Math.max(0, sheets.findIndex((each) => written(each).length > 0));
  const rows = written(sheets[first]).slice(0, ROWS);
  const columns = Math.min(COLUMNS, Math.max(1, ...rows.map((row) => row.findLastIndex(Boolean) + 1)));
  // Whatever stands over numbers keeps to their side.
  const hasNumbers = Array.from({ length: columns }, (_, column) => rows.some((row) => looksLikeNumber(row[column])));
  return (
    <>
      <span className={styles.sheet} style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, max-content))` }}>
        {rows.map((row, index) => (
          // oxlint-disable-next-line react/no-array-index-key -- rows of one version never move
          <span key={index} className={styles.cells}>
            {/* A heading runs on across the empty cells beside it. */}
            {row.slice(0, row.findLastIndex(Boolean) === 0 ? 1 : columns).map((cell, column) => (
              // oxlint-disable-next-line react/no-array-index-key -- as above
              <span key={column} data-number={hasNumbers[column] || undefined}>{cell}</span>
            ))}
          </span>
        ))}
      </span>
      {first === 0 ? <First of={sheets.length} what="sheet" /> : <span className={styles.label}>{`One of ${count(sheets.length, "sheet")}`}</span>}
    </>
  );
}

const First = ({ of, what }: { of: number; what: string }) => of > 1 && <span className={styles.label}>{`The first of ${count(of, what)}`}</span>;

const unitOf = ({ kind, filename }: Deliverable) => (kind === "software" ? "line" : /\.xls[xm]$/i.test(filename) ? "cell" : "paragraph");

/** How much of the file the cutting stands for. */
function sizeWords(lines: readonly Line[], unit: string): string {
  const { changed, total: all } = sizeOf(lines);
  // Empty lines count in a program, where a person looks for the number.
  const total = unit === "line" ? Math.max(changed, ...lines.slice(-1).map(({ number }) => number)) : all;
  const size = `${total.toLocaleString("en-GB")} ${unit}${total === 1 ? "" : "s"}`;
  return changed > 0 ? `${changed.toLocaleString("en-GB")} of ${size} changed` : `The beginning of ${size}`;
}

function Row({ line, isCode, isTitle }: { line: Line; isCode: boolean; isTitle: boolean }) {
  const { spans, number } = line;
  const only = onlyOf(line);
  return (
    <span className={styles.line} data-only={only} data-title={isTitle || undefined} dir="auto">
      {isCode && <span className={styles.number}>{number}</span>}
      <span>
        {(isCode ? spans : readable(spans)).map(({ text, as }, index) =>
          // oxlint-disable-next-line react/no-array-index-key -- as above
          as === "same" ? <span key={index}>{text}</span> : as === "added" ? <ins key={index}>{text}</ins> : <del key={index}>{text}</del>,
        )}
      </span>
    </span>
  );
}
