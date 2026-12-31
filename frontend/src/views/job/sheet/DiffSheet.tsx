import type { ReactNode } from "react";
import { useState } from "react";
import type { Deliverable, DiffPart } from "@/api/contract";
import { useVersionDiff } from "@/api/deliverables";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Sheet } from "@/components/Sheet";
import { count } from "@/lib/time";
import { useProof } from "../proof";
import styles from "./Sheet.module.css";

/** What changed between two versions, in the words themselves. Long stretches without a change are folded. */
export function DiffSheet({ deliverable, version, before }: { deliverable: Deliverable; version: number; before: number }) {
  const { job } = useProof();
  const diff = useVersionDiff(job.id, deliverable.id, version, before);
  const between = deliverable.versions.filter((each) => each.number > before && each.number <= version && each.note !== "");
  return (
    <Loaded query={diff} reading="Comparing the two versions">
      {({ parts, note }) => {
        const changed = parts.filter((part) => part.kind !== "same" && part.before !== part.after).length;
        return (
          <Sheet className={`${styles.paper} ${styles.changes}`}>
            <p className={styles.changesTitle}>
              {changed === 0 ? `No words differ between versions ${before} and ${version}.` : `Changes since version ${before}`}
            </p>
            {note && <p className={styles.changesTitle}>{note}</p>}
            {between.length > 0 && (
              <ul className={styles.changesNotes}>
                {between.map((each) => (
                  <li key={each.number}>{`Version ${each.number}: ${each.note}`}</li>
                ))}
              </ul>
            )}
            <div className={styles.changesText}>
              {/* oxlint-disable-next-line react/no-array-index-key -- the parts of one comparison never move */}
              {changed > 0 && parts.map((part, index) => <Part key={index} part={part} first={index === 0} last={index === parts.length - 1} />)}
            </div>
          </Sheet>
        );
      }}
    </Loaded>
  );
}

const CONTEXT = 160;

function Part({ part, first, last }: { part: DiffPart; first: boolean; last: boolean }) {
  const [open, setOpen] = useState(false);
  if (part.kind !== "same") {
    // A line that only moved has no words to strike out.
    return (
      <>
        {part.before.trim() && <del>{withNumbers(part.before)}</del>}
        {part.after.trim() ? <ins>{withNumbers(part.after)}</ins> : part.after}
      </>
    );
  }
  const text = part.after;
  if (open || text.length < CONTEXT * 3) return withNumbers(text);
  // Whole words only: what is cut in two goes with the hidden ones.
  const head = first ? "" : text.slice(0, CONTEXT).replace(/\S+$/, "");
  const tail = last ? "" : text.slice(-CONTEXT).replace(/^\S+/, "");
  const hidden = text.slice(head.length, text.length - tail.length).split(/\s+/).filter(Boolean).length;
  return (
    <>
      {withNumbers(head)}
      <TextButton className={styles.folded} onClick={() => setOpen(true)}>
        {`${count(hidden, "word")} without a change`}
      </TextButton>
      {withNumbers(tail.trimStart())}
    </>
  );
}

/** The words as a reader meets them: claims as numbers, without the marks for headings and bold. */
function withNumbers(text: string): ReactNode {
  const pieces = text.replaceAll(/^#{1,6} |\*\*/gm, "").split(/\[\^c(\d+)\]/);
  // oxlint-disable-next-line react/no-array-index-key -- pieces never move
  return pieces.map((piece, index) => (index % 2 === 0 ? piece : <sup key={index}>{piece}</sup>));
}
