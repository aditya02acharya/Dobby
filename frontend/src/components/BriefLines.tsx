import type { ClipboardEvent, KeyboardEvent } from "react";
import { useLayoutEffect, useRef } from "react";
import type { Caret, Line, Written } from "@/lib/brief";
import { breakLine, joinAbove, pasteInto, write } from "@/lib/brief";
import styles from "./BriefLines.module.css";

export interface BriefLinesProps {
  lines: readonly Line[];
  onChange: (lines: Line[]) => void;
  /** "Line 1 of the brief" */
  of?: string;
  /** For the first line, and for the second once the first is written. */
  prompts?: readonly [string, string];
  size?: "usual" | "large";
  /** The `N` key goes to the first line. For a sheet that starts a new job. */
  forNewJob?: boolean;
  disabled?: boolean;
  /** Files among what was pasted. */
  onFiles?: (files: File[]) => void;
}

/**
 * One requirement to a line. Enter makes the next line, Backspace at the start joins the one above,
 * the arrow keys go from line to line, and a pasted list becomes one line for each item.
 */
export function BriefLines({ lines, onChange, of = "the brief", prompts, size = "usual", forNewJob, disabled, onFiles }: BriefLinesProps) {
  const areas = useRef(new Map<number, HTMLTextAreaElement>());
  const caret = useRef<Caret | null>(null);

  // The line that the caret goes to may be new, so it moves once React has drawn it.
  useLayoutEffect(() => {
    if (!caret.current) return;
    const area = areas.current.get(caret.current.line);
    area?.focus();
    area?.setSelectionRange(caret.current.at, caret.current.at);
    caret.current = null;
  });

  const take = (written: Written | null, event: { preventDefault: () => void }) => {
    if (!written) return;
    event.preventDefault();
    caret.current = written.caret;
    onChange(written.lines);
  };

  const goTo = (index: number, end: "start" | "end"): boolean => {
    const line = lines[index];
    const area = line && areas.current.get(line.id);
    if (!area) return false;
    const at = end === "start" ? 0 : area.value.length;
    area.focus();
    area.setSelectionRange(at, at);
    return true;
  };

  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>, line: Line, index: number) => {
    // Enter also finishes a word in Japanese, Chinese and Korean input.
    if (event.nativeEvent.isComposing || event.altKey) return;
    const { selectionStart: from, selectionEnd: to, value } = event.currentTarget;
    if (event.key === "Enter" && !event.ctrlKey && !event.metaKey) {
      event.preventDefault();
      take(breakLine(lines, line.id, from, to), event);
    } else if (event.key === "Backspace" && from === 0 && to === 0) {
      take(joinAbove(lines, line.id), event);
    } else if (event.key === "ArrowUp" && !event.shiftKey && from === 0 && to === 0) {
      if (goTo(index - 1, "end")) event.preventDefault();
    } else if (event.key === "ArrowDown" && !event.shiftKey && from === value.length && to === value.length) {
      if (goTo(index + 1, "start")) event.preventDefault();
    }
  };

  const onPaste = (event: ClipboardEvent<HTMLTextAreaElement>, line: Line) => {
    const files = Array.from(event.clipboardData.files);
    const text = event.clipboardData.getData("text/plain");
    if (onFiles && files.length > 0 && text === "") {
      event.preventDefault();
      onFiles(files);
      return;
    }
    const { selectionStart: from, selectionEnd: to } = event.currentTarget;
    take(pasteInto(lines, line.id, from, to, text), event);
  };

  return (
    <ol className={styles.lines} data-size={size}>
      {lines.map((line, index) => (
        <li key={line.id} className={styles.line} data-written={line.text.trim() !== "" || undefined}>
          <span className={styles.number} aria-hidden="true">
            {index + 1}
          </span>
          <textarea
            ref={(area) => {
              if (area) areas.current.set(line.id, area);
              else areas.current.delete(line.id);
            }}
            className={styles.text}
            rows={1}
            aria-label={`Line ${index + 1} of ${of}`}
            data-new-job-line={(forNewJob && index === 0) || undefined}
            placeholder={promptFor(index, lines, prompts)}
            value={line.text}
            disabled={disabled}
            onChange={(event) => onChange(write(lines, line.id, event.target.value.replaceAll("\n", " ")))}
            onKeyDown={(event) => onKey(event, line, index)}
            onPaste={(event) => onPaste(event, line)}
          />
        </li>
      ))}
    </ol>
  );
}

function promptFor(index: number, lines: readonly Line[], prompts?: readonly [string, string]): string | undefined {
  if (index === 0) return prompts?.[0];
  return index === 1 && lines[0]?.text.trim() ? prompts?.[1] : undefined;
}
