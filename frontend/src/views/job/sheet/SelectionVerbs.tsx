import { useEffect, useState } from "react";
import { useSendCommand } from "@/api/commands";
import { useSettlePassage } from "@/api/deliverables";
import { Problem } from "@/components/Said";
import { asWritten } from "@/lib/findWords";
import { askForProof, useProof } from "../proof";
import styles from "./Sheet.module.css";

interface Selected {
  words: string;
  top: number;
  left: number;
  below: boolean;
}

const HEIGHT = 44;
const done = () => getSelection()?.removeAllRanges();

/** Three things to do with words selected on the sheet, right where they are. */
export function SelectionVerbs({ sheet, deliverable, text }: { sheet: HTMLElement | null; deliverable: string; text: string }) {
  const { job, mayAct, ended, instruct } = useProof();
  const [selected, setSelected] = useState<Selected | null>(null);
  const [problem, setProblem] = useState<Error | null>(null);
  const send = useSendCommand(job.id);
  const settle = useSettlePassage(job.id, deliverable);

  useEffect(() => {
    if (!sheet || !mayAct) return undefined;
    const read = () => {
      setSelected(selectionIn(sheet));
      setProblem(null);
    };
    document.addEventListener("selectionchange", read);
    return () => document.removeEventListener("selectionchange", read);
  }, [sheet, mayAct]);

  if (!selected) {
    // The words turn to ink where they stand. Somebody who does not see that is told.
    return (
      <p className="visually-hidden" role="status">
        {settle.isSuccess && "Settled. Dobby does not change these words."}
      </p>
    );
  }
  const { words } = selected;
  const keep = () => {
    const written = asWritten(text, words);
    if (written === null) setProblem(new Error("These words are not in the text of the file as they stand here. Select fewer of them, or edit the text."));
    else settle.mutate({ text: written }, { onSuccess: done, onError: setProblem });
  };
  return (
    <div
      className={styles.selection}
      role="toolbar"
      aria-label="About the selected words"
      data-below={selected.below || undefined}
      style={{ top: selected.top, left: selected.left }}
      // Pressing a button must not take the selection away before the click arrives.
      onPointerDown={(event) => event.preventDefault()}
    >
      <button
        type="button"
        onClick={() => {
          instruct({ passage: words, deliverableId: deliverable });
          done();
        }}
      >
        Change this
      </button>
      <button type="button" disabled={settle.isPending} onClick={keep}>
        Keep this wording
      </button>
      <button
        type="button"
        onClick={() => {
          send.mutate(askForProof(words, deliverable, ended));
          done();
        }}
      >
        Ask for proof
      </button>
      {problem && <Problem error={problem} />}
    </div>
  );
}

function selectionIn(sheet: HTMLElement): Selected | null {
  const selection = getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
  const range = selection.getRangeAt(0);
  if (!sheet.contains(range.commonAncestorContainer)) return null;
  const words = selection.toString().trim();
  if (!/[\p{L}\p{N}]/u.test(words)) return null;
  const at = range.getBoundingClientRect();
  const page = sheet.getBoundingClientRect();
  // Under the bar with the tabs there is no room above the first line, so it goes below the last.
  const below = at.top < 160;
  return {
    words,
    top: Math.round(below ? at.bottom - page.top + 8 : at.top - page.top - HEIGHT - 4),
    left: Math.round(Math.max(0, Math.min(at.left - page.left, page.width - 380))),
    below,
  };
}
