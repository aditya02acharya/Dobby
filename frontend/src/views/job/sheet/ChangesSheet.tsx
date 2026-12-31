import { useMemo, useState } from "react";
import { patchUrl, useCodeChanges } from "@/api/changes";
import type { ChangedFile, Deliverable } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Differences } from "@/components/Differences";
import { DownloadLink } from "@/components/DownloadLink";
import { Loaded } from "@/components/Loaded";
import { Sheet } from "@/components/Sheet";
import type { ChangedPassage } from "@/lib/passages";
import { changedPassages } from "@/lib/passages";
import { useProof } from "../proof";
import styles from "./Code.module.css";
import paper from "./Sheet.module.css";

type Line = ChangedFile["lines"][number];

export interface ChangesSheetProps {
  deliverable: Deliverable;
  version: number;
  /** A program is read line by line, and anything else by its passages. */
  isCode: boolean;
}

/** What was changed in a file that a person handed over. What stayed the same is folded away, or left out. */
export function ChangesSheet({ deliverable, version, isCode }: ChangesSheetProps) {
  const { job, go } = useProof();
  const changes = useCodeChanges(job.id, deliverable.id, version);
  const whole = (
    <TextButton onClick={() => go({ view: isCode ? "code" : undefined, compare: undefined })}>{isCode ? "Show the code" : "Show the whole"}</TextButton>
  );
  return (
    <>
      {/* Comparing takes a moment, and may fail. The file itself is there. */}
      {!changes.data && <p className={styles.switch}>{whole}</p>}
      <Loaded query={changes} reading="Comparing the files">
      {({ against, files, shortened }) => {
        const passages = isCode ? [] : changedPassages(files.flatMap((file) => file.lines));
        const differs = shortened || (isCode ? files : passages).length > 0;
        return (
          <div className={styles.program}>
            <div className={styles.tools}>
              <h2>{differs ? `What changed in ${against}` : `${isCode ? "Nothing differs" : "No words differ"} from ${against}`}</h2>
              {whole}
              {isCode && files.length > 0 && <DownloadLink href={patchUrl(job.id, deliverable.id, version)}>Download the changes only</DownloadLink>}
            </div>
            {isCode && files.map((file) => <File key={file.path} file={file} named={files.length > 1 || file.path !== against} />)}
            {passages.length > 0 && <Passages passages={passages} />}
            {shortened && <p>{`There are more changes than fit here.${isCode ? " The download has all of them." : ""}`}</p>}
          </div>
        );
      }}
      </Loaded>
    </>
  );
}

/** Before and after of each passage that changed, under the heading where it stands. */
function Passages({ passages }: { passages: readonly ChangedPassage[] }) {
  return (
    <Sheet className={`${paper.paper} ${paper.changes}`}>
      <ol className={paper.passages} aria-label="Changed passages">
        {passages.map(({ under, stretches }, index) => (
          // oxlint-disable-next-line react/no-array-index-key -- the passages of one comparison never move
          <li key={index}>
            {under !== "" && under !== passages[index - 1]?.under && <h3>{under}</h3>}
            <p className={paper.changesText}>
              <Differences stretches={stretches} />
            </p>
          </li>
        ))}
      </ol>
    </Sheet>
  );
}

const statusWords: Record<string, string> = { added: "A new file", removed: "Taken out" };

function File({ file: { path, status, lines, runs_by_itself: runs }, named }: { file: ChangedFile; named: boolean }) {
  const stretches = useMemo(() => folded(lines), [lines]);
  return (
    <section aria-label={path} className={styles.file}>
      {named && (
        <h3>
          {path} {statusWords[status] && <span className="quiet small">{statusWords[status]}</span>}
        </h3>
      )}
      {runs && <p>This file runs by itself when the project is installed or tested, without anybody starting it. Read it first.</p>}
      {lines.length === 0 ? (
        <p className="quiet small">It is not text, so its lines cannot be shown.</p>
      ) : (
        <Sheet className={styles.code} tabIndex={0} role="region" aria-label={`Lines of ${path}`}>
          <div className={styles.changed}>
            {stretches.map((stretch) => (
              <Stretch key={`${stretch.lines[0]!.before} ${stretch.lines[0]!.after}`} {...stretch} />
            ))}
          </div>
        </Sheet>
      )}
    </section>
  );
}

const NEAR = 3;

/** Cuts the lines into stretches: those to show, and long runs without a change. */
export function folded(lines: readonly Line[]): { fold: boolean; lines: Line[] }[] {
  const shown = lines.map((_, index) => lines.slice(Math.max(0, index - NEAR), index + NEAR + 1).some(({ kind }) => kind !== "same"));
  const stretches: { fold: boolean; lines: Line[] }[] = [];
  for (const [index, line] of lines.entries()) {
    const fold = !shown[index];
    const current = stretches.at(-1);
    if (current?.fold === fold) current.lines.push(line);
    else stretches.push({ fold, lines: [line] });
  }
  return stretches;
}

function Stretch({ fold, lines }: { fold: boolean; lines: Line[] }) {
  const [open, setOpen] = useState(false);
  if (fold && !open && lines.length > 1) {
    return (
      <TextButton className={styles.folded} onClick={() => setOpen(true)}>
        {`Lines ${lines[0]!.after} to ${lines.at(-1)!.after} are the same`}
      </TextButton>
    );
  }
  return lines.map((line) => <Changed key={`${line.before} ${line.after}`} line={line} />);
}

function Changed({ line: { kind, before, after, text } }: { line: Line }) {
  const Tag = kind === "removed" ? "del" : "span";
  const indent = /^\s*/.exec(text)![0]; // a stroke through nothing looks like a rule
  return (
    <div className={styles.line} data-kind={kind}>
      <span className={styles.number} aria-hidden="true">
        {after ?? before}
      </span>
      {kind !== "same" && <span className={`visually-hidden ${styles.said}`}>{kind === "added" ? "Added: " : "Removed: "}</span>}
      <code>
        {indent}
        <Tag>{text.slice(indent.length)}</Tag>
        {"\n"}
      </code>
    </div>
  );
}
