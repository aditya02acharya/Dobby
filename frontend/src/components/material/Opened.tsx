import type { ReactNode } from "react";
import type { FileInfo, MaterialUse, Member, Peek, SheetPreview } from "@/api/contract";
import { fileUrl, useLook, usePeek } from "@/api/files";
import { Loaded } from "@/components/Loaded";
import { sizeWords } from "@/lib/size";
import { count } from "@/lib/time";
import { LookView } from "./LookView";
import styles from "./Material.module.css";

export interface OpenedProps {
  file: FileInfo;
  use: MaterialUse;
  /** What can be done with it. */
  children?: ReactNode;
}

/** What Dobby found in a file, under its row. */
export function Opened({ file, use, children }: OpenedProps) {
  const { job_title: job, version } = file.origin;
  return (
    <div className={styles.opened}>
      <p className="quiet small">
        {[file.receipt.what, sizeWords(file.size_bytes), job && `from ${job}${version === null ? "" : `, version ${version}`}`].filter(Boolean).join(", ")}
      </p>
      {file.has_look && use === "look" ? <OfLook id={file.id} /> : <Beginning file={file} />}
      {children && <div className={styles.acts}>{children}</div>}
    </div>
  );
}

function OfLook({ id }: { id: string }) {
  return (
    <Loaded query={useLook(id)} reading="Reading its look">
      {(look) => <LookView look={look} />}
    </Loaded>
  );
}

function Beginning({ file }: { file: FileInfo }) {
  return (
    <Loaded query={usePeek(file.id)} reading="Reading its beginning">
      {(peek) => <Beginnings file={file} peek={peek} />}
    </Loaded>
  );
}

function Beginnings({ file, peek }: { file: FileInfo; peek: Peek }) {
  if (peek.kind === "picture") return <img className={styles.picture} src={fileUrl(file.id)} alt={file.name} />;
  if (peek.members.length > 0) return <Members members={peek.members} more={peek.more} />;
  if (peek.sheets.length > 0) return peek.sheets.map((sheet) => <Rows key={sheet.name} sheet={sheet} named={peek.sheets.length > 1} />);
  return peek.text ? <Lines text={peek.text} code={peek.kind === "code"} /> : null;
}

function Lines({ text, code }: { text: string; code: boolean }) {
  const lines = text.replace(/\n$/, "").split("\n");
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, and has to with the keyboard
    <div className={styles.beginning} data-code={code || undefined} role="group" aria-label="Its first lines" tabIndex={0}>
      {code ? (
        <ol>
          {lines.map((line, index) => (
            // oxlint-disable-next-line react/no-array-index-key -- a line has no other name than its number
            <li key={index}>
              <code>{line || " "}</code>
            </li>
          ))}
        </ol>
      ) : (
        <p>{text}</p>
      )}
    </div>
  );
}

function Rows({ sheet, named }: { sheet: SheetPreview; named: boolean }) {
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, and has to with the keyboard
    <div className={styles.beginning} role="group" aria-label={`First rows of ${sheet.name || "the table"}`} tabIndex={0}>
      <table>
        {named && <caption>{sheet.name}</caption>}
        <tbody>
          {sheet.rows.map((row, index) => (
            // oxlint-disable-next-line react/no-array-index-key -- a row has no other name than its number
            <tr key={index}>
              {row.map((cell, column) => (
                // oxlint-disable-next-line react/no-array-index-key
                <td key={column}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Members({ members, more }: { members: readonly Member[]; more: number }) {
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, and has to with the keyboard
    <div className={styles.beginning} role="group" aria-label="Files in it" tabIndex={0}>
      <ul>
        {members.map(({ path, size_bytes: size }) => (
          <li key={path}>
            {path} <span className="quiet">{sizeWords(size)}</span>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="quiet">{`and ${count(more, "more file")}`}</p>}
    </div>
  );
}
