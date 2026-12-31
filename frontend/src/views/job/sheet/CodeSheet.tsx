import type { ReactNode } from "react";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useProjectFiles, useProjectText } from "@/api/changes";
import type { Deliverable, DeliverableContent } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Note } from "@/components/ManuscriptSpots";
import { Sheet } from "@/components/Sheet";
import { copyText } from "@/lib/clipboard";
import type { CodePart } from "@/lib/code";
import { codeLines } from "@/lib/code";
import { sizeWords } from "@/lib/size";
import { count } from "@/lib/time";
import { useDeciding } from "../digest/deciding";
import { placesIn } from "../digest/spots";
import { useProof } from "../proof";
import styles from "./Code.module.css";
import { NoPreview } from "./NoPreview";

/** A program, or a project with its files, as it is written. */
export function CodeSheet({ deliverable, content }: { deliverable: Deliverable; content: DeliverableContent }) {
  const { go } = useProof();
  return (
    <>
      {deliverable.base && deliverable.repairs && (
        <p className={styles.switch}>
          <TextButton onClick={() => go({ view: undefined, compare: 0 })}>What changed</TextButton>
        </p>
      )}
      {content.text !== null ? (
        <Program deliverable={deliverable.id} version={content.version} text={content.text} path={deliverable.filename} />
      ) : (
        <Project deliverable={deliverable} version={content.version} />
      )}
    </>
  );
}

function Project({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { job, search, go } = useProof();
  const files = useProjectFiles(job.id, deliverable.id, version, true);
  const [wanted, setWanted] = useState("");
  const { digest, looks } = useDeciding();
  const whole = placesIn(digest, { deliverable_id: deliverable.id, version }).filter(({ spot }) => spot.kind === "file");
  const spotsOf = (path: string) => whole.filter(({ spot }) => spot.path === path).map(({ key }) => key);
  const isLit = (path: string) => spotsOf(path).some((key) => looks.get(key)?.lit);
  return (
    <Loaded query={files} reading="Reading the files">
      {(found) => {
        // What the open question is about comes first, and the first of it is open.
        const members = found.toSorted((one, other) => Number(isLit(other.path)) - Number(isLit(one.path)));
        const path = members.find((each) => each.path === search.file)?.path ?? members.find((each) => !each.path.endsWith("/"))?.path;
        const listed = members.filter((each) => each.path.toLowerCase().includes(wanted.trim().toLowerCase()));
        return (
          <div className={styles.project}>
            <nav aria-label="Files of the project" className={styles.files}>
              {members.length > 12 && (
                <input type="search" aria-label="Find a file" placeholder="Find a file" value={wanted} onChange={(event) => setWanted(event.target.value)} />
              )}
              <ul>
                {listed.map((each) => (
                  <li key={each.path}>
                    <button type="button" data-spot={spotsOf(each.path).join(" ") || undefined} data-lit={isLit(each.path) || undefined} aria-current={each.path === path || undefined} title={sizeWords(each.size_bytes)} onClick={() => go({ file: each.path })}>
                      {each.path}
                    </button>
                  </li>
                ))}
              </ul>
            </nav>
            {path === undefined ? <p>There is no file in it.</p> : <Member key={path} deliverable={deliverable.id} version={version} path={path} />}
          </div>
        );
      }}
    </Loaded>
  );
}

function Member({ deliverable, version, path }: { deliverable: string; version: number; path: string }) {
  const { job } = useProof();
  const file = useProjectText(job.id, deliverable, version, path);
  return (
    <Loaded query={file} reading={`Reading ${path}`}>
      {({ text }) =>
        text === null ? <NoPreview filename={path} /> : <Program deliverable={deliverable} version={version} text={text} path={path} member={path} />
      }
    </Loaded>
  );
}

const LINE = 21;
/** Up to this many lines the page is as long as the file. Above it, only what is in view is drawn. */
const WHOLE = 300;
const BEYOND = 20;
/** A library that was packed into a page is one line of half a million characters, which no browser draws. */
const DRAWN = 5_000;

interface Lines {
  start: number;
  end: number;
}

export interface ProgramProps {
  deliverable: string;
  version: number;
  text: string;
  /** What it is called, for whoever reads it. */
  path: string;
  /** Its path in the project, when it is one file of several. */
  member?: string;
}

export function Program({ deliverable, version, text, path, member = "" }: ProgramProps) {
  const { mayAct, about, instruct } = useProof();
  const { digest, looks, went } = useDeciding();
  const spots = useMemo(
    () => placesIn(digest, { deliverable_id: deliverable, version }).filter(({ spot }) => spot.kind === "lines" && spot.start !== null && (spot.path === member || member === "")),
    [digest, deliverable, version, member],
  );
  const lines = useMemo(() => codeLines(text, path).map(shortened), [text, path]);
  const widest = useMemo(() => lines.reduce((most, parts) => Math.max(most, parts.reduce((sum, part) => sum + part.text.length + 3 * (part.text.split("\t").length - 1), 0)), 0), [lines]);
  const [from, setFrom] = useState(0);
  const [height, setHeight] = useState(900);
  const [chosen, setChosen] = useState<Lines | null>(null);
  const [said, setSaid] = useState("");
  const box = useRef<HTMLDivElement>(null);
  /** The line that was looked for, until it has been drawn and brought into view. */
  const sought = useRef<number | null>(null);
  const long = lines.length > WHOLE;
  const first = long ? Math.max(0, Math.floor(from / LINE) - BEYOND) : 0;
  const last = long ? Math.min(lines.length, Math.ceil((from + height) / LINE) + BEYOND) : lines.length;

  const show = (line: number) => {
    setChosen({ start: line, end: line });
    sought.current = line;
    if (long && box.current) box.current.scrollTop = Math.max(0, (line - 1) * LINE - box.current.clientHeight / 3);
  };
  useEffect(() => {
    const line = sought.current === null ? null : box.current?.querySelector(`[data-line="${sought.current}"]`);
    if (!line) return;
    sought.current = null;
    line.scrollIntoView({ block: "center" });
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- it is drawn after the box has scrolled
  }, [chosen, from]);
  // Only the lines in view are drawn in a long file, so it has to be brought to the place first.
  const wanted = spots.find(({ key }) => key === went)?.spot.start ?? null;
  useEffect(() => {
    if (long && wanted !== null && box.current) box.current.scrollTop = Math.max(0, (wanted - 1) * LINE - box.current.clientHeight / 3);
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- somebody may be brought to one line from two places
  }, [long, wanted, went]);
  const choose = (line: number, extend: boolean) =>
    setChosen((now) => {
      if (extend && now) return { start: Math.min(now.start, line), end: Math.max(now.end, line) };
      return now?.start === line && now.end === line ? null : { start: line, end: line };
    });

  return (
    <div className={styles.program}>
      <div className={styles.tools}>
        <Find text={text} onFound={show} />
        <span role="status" className="quiet small">
          {said}
        </span>
        <TextButton onClick={() => void copyText(text).then((done) => setSaid(done ? "Copied" : "Your browser did not allow copying."))}>Copy</TextButton>
        {chosen && mayAct && (
          <TextButton
            onClick={() => {
              const place = { kind: "lines", path: path.slice(0, 500), ...chosen, words: `${linesWords(chosen)} of ${path}`.slice(0, 500) };
              const others = (about?.deliverableId === deliverable ? (about.places ?? []) : []).filter(({ words }) => words !== place.words);
              instruct({ deliverableId: deliverable, places: [...others, place] });
            }}
          >
            {`Correct ${linesWords(chosen)}`}
          </TextButton>
        )}
      </div>
      <Sheet
        ref={box}
        className={styles.code}
        data-long={long || undefined}
        tabIndex={0}
        role="region"
        aria-label={`${path}, ${count(lines.length, "line")}`}
        onScroll={
          long
            ? (event) => {
                setFrom(event.currentTarget.scrollTop);
                setHeight(event.currentTarget.clientHeight);
              }
            : undefined
        }
      >
        <div style={{ height: long ? lines.length * LINE : undefined, minWidth: `calc(${widest}ch + 5.5em)` }}>
          <div style={{ paddingTop: first * LINE }}>
            {lines.slice(first, last).map((parts, index) => {
              const line = first + index + 1;
              const here = spots.filter(({ spot }) => line >= spot.start! && line <= (spot.end ?? spot.start!));
              const looksHere = here.flatMap(({ key }) => looks.get(key) ?? []);
              return (
                <Fragment key={line}>
                <div className={styles.line} data-line={line} data-spot={here.filter(({ spot }) => spot.start === line).map(({ key }) => key).join(" ") || undefined} data-lit={looksHere.some(({ lit }) => lit) || undefined} data-wrong={looksHere.some(({ wrong }) => wrong) || undefined} data-chosen={(chosen && line >= chosen.start && line <= chosen.end) || undefined}>
                  <LineNumber line={line} onChoose={mayAct ? choose : undefined} />
                  <code>
                    {parts.map((part, place) => (
                      // oxlint-disable-next-line react/no-array-index-key -- a part is its place in the line
                      <Part key={place} comment={part.comment}>{part.text}</Part>
                    ))}
                    {"\n"}
                  </code>
                </div>
                {here.map(({ key, spot }) => {
                  const look = looks.get(key);
                  return look?.note && line === (spot.end ?? spot.start) && <Note key={key} look={look} />;
                })}
                </Fragment>
              );
            })}
          </div>
        </div>
      </Sheet>
    </div>
  );
}

function shortened(parts: CodePart[]): CodePart[] {
  const length = parts.reduce((sum, part) => sum + part.text.length, 0);
  if (length <= DRAWN) return parts;
  let room = DRAWN;
  const drawn = parts.map(({ text, comment }) => {
    const kept = text.slice(0, room);
    room -= kept.length;
    return { text: kept, comment };
  });
  return [...drawn.filter(({ text }) => text !== ""), { text: ` … ${(length - DRAWN).toLocaleString("en")} more characters`, comment: true }];
}

const linesWords = ({ start, end }: Lines): string => (start === end ? `line ${start}` : `lines ${start} to ${end}`);

const Part = ({ comment, children }: { comment: boolean; children: ReactNode }) => (comment ? <i>{children}</i> : children);

/** A mouse picks a line by its number, and with Shift all up to it. A keyboard finds one by its words. */
function LineNumber({ line, onChoose }: { line: number; onChoose: ((line: number, extend: boolean) => void) | undefined }) {
  return (
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions -- see above
    <span className={styles.number} aria-hidden="true" data-pick={onChoose ? "" : undefined} onClick={(event) => onChoose?.(line, event.shiftKey)}>
      {line}
    </span>
  );
}

/** Only the lines in view are on the page, so the browser's own search would miss the others. */
function Find({ text, onFound }: { text: string; onFound: (line: number) => void }) {
  const [words, setWords] = useState("");
  const [at, setAt] = useState(-1);
  const found = useMemo(() => {
    const wanted = words.toLowerCase();
    if (wanted === "") return [];
    return text.split("\n").flatMap((line, index) => (line.toLowerCase().includes(wanted) ? [index + 1] : []));
  }, [text, words]);
  const next = () => {
    if (found.length === 0) return;
    const to = (at + 1) % found.length;
    setAt(to);
    onFound(found[to]!);
  };
  return (
    <form
      className={styles.find}
      role="search"
      onSubmit={(event) => {
        event.preventDefault();
        next();
      }}
    >
      <input
        type="search"
        aria-label="Find in this file"
        placeholder="Find in this file"
        value={words}
        onChange={(event) => {
          setWords(event.target.value);
          setAt(-1);
        }}
      />
      {words !== "" && (
        <span role="status" className="quiet small">
          {found.length === 0 ? "Not in this file" : at < 0 ? `On ${count(found.length, "line")}. Press Enter` : `${at + 1} of ${found.length}`}
        </span>
      )}
    </form>
  );
}
