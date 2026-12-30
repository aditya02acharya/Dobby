import { useEffect, useState } from "react";
import type { CommandCreate } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useProof } from "../proof";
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
export function SelectionVerbs({ sheet, deliverable }: { sheet: HTMLElement | null; deliverable: string }) {
  const { job, mayAct, ended, instruct } = useProof();
  const [selected, setSelected] = useState<Selected | null>(null);
  const send = useSendCommand(job.id);

  useEffect(() => {
    if (!sheet || !mayAct) return undefined;
    const read = () => setSelected(selectionIn(sheet));
    document.addEventListener("selectionchange", read);
    return () => document.removeEventListener("selectionchange", read);
  }, [sheet, mayAct]);

  if (!selected) return null;
  const { words } = selected;
  const tell = (text: string) => {
    const command: CommandCreate = { kind: ended ? "revise" : "steer", text, passage: words, deliverable_id: deliverable, timing: "after_step" };
    send.mutate(command);
    done();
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
      <button type="button" onClick={() => tell("Keep this wording exactly as it is.")}>
        Keep this wording
      </button>
      <button type="button" onClick={() => tell("Show the proof for this, or take it out.")}>
        Ask for proof
      </button>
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
