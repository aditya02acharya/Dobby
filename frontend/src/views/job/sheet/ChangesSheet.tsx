import { useMemo, useState } from "react";
import { patchUrl, useCodeChanges } from "@/api/changes";
import type { ChangedFile, Deliverable } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { DownloadLink } from "@/components/DownloadLink";
import { Loaded } from "@/components/Loaded";
import { Sheet } from "@/components/Sheet";
import { useProof } from "../proof";
import styles from "./Code.module.css";

type Line = ChangedFile["lines"][number];

/** What was changed in a program, line by line. What stayed the same is folded away. */
export function ChangesSheet({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { job, go } = useProof();
  const changes = useCodeChanges(job.id, deliverable.id, version);
  return (
    <Loaded query={changes} reading="Comparing the files">
      {({ against, files, shortened }) => (
        <div className={styles.program}>
          <div className={styles.tools}>
            <h2>{files.length === 0 ? `Nothing differs from ${against}` : `What changed in ${against}`}</h2>
            <TextButton onClick={() => go({ compare: undefined })}>Show the code</TextButton>
            {files.length > 0 && <DownloadLink href={patchUrl(job.id, deliverable.id, version)}>Download the changes only</DownloadLink>}
          </div>
          {files.map((file) => (
            <File key={file.path} file={file} named={files.length > 1 || file.path !== against} />
          ))}
          {shortened && <p>There are more changes than fit here. The download has all of them.</p>}
        </div>
      )}
    </Loaded>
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
