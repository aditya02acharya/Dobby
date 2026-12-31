import type { ComponentProps } from "react";
import { useId, useState } from "react";
import styles from "./Blank.module.css";

// Blanks in a sentence. Limits, model choices and permissions are read as prose and edited in place.

interface BlankBase {
  /** Says what the blank is for to someone who cannot see the sentence round it. */
  label: string;
  /** Ink: the person set this. Without it the blank shows a default, with a dashed underline. */
  set?: boolean | undefined;
}

export interface BlankChoiceProps<T extends string> extends BlankBase {
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  disabled?: boolean;
  /** Blue: Dobby guessed it. */
  guessed?: boolean;
}

export function BlankChoice<T extends string>({ label, set, value, options, onChange, disabled, guessed }: BlankChoiceProps<T>) {
  return (
    <select
      className={styles.blank}
      data-set={set || undefined}
      data-guessed={guessed || undefined}
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value as T)}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

export interface BlankTextProps extends BlankBase {
  value: string;
  /** Returns the value to keep, or a sentence saying what is wrong with it. */
  read: (text: string) => { value: string } | { problem: string };
  onChange: (value: string) => void;
  inputMode?: ComponentProps<"input">["inputMode"];
  placeholder?: string;
}

/** Takes what was typed on Enter or on leaving the blank. Escape puts back what was there. */
export function BlankText({ label, set, value, read, onChange, inputMode, placeholder }: BlankTextProps) {
  const id = useId();
  const [draft, setDraft] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const shown = draft ?? value;

  const commit = () => {
    if (draft === null || draft === value) {
      setDraft(null);
      setProblem(null);
      return;
    }
    const result = read(draft);
    if ("problem" in result) {
      setProblem(result.problem);
      return;
    }
    setDraft(null);
    setProblem(null);
    onChange(result.value);
  };

  return (
    <>
      <input
        className={styles.blank}
        data-set={set || undefined}
        aria-label={label}
        aria-invalid={problem !== null || undefined}
        aria-describedby={problem === null ? undefined : id}
        value={shown}
        size={Math.max(4, (shown || placeholder || "").length)}
        inputMode={inputMode}
        placeholder={placeholder}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.ctrlKey && !event.metaKey) {
            event.preventDefault();
            commit();
          } else if (event.key === "Escape" && draft !== null) {
            event.stopPropagation();
            setDraft(null);
            setProblem(null);
          }
        }}
      />
      {problem !== null && <BlankProblem id={id}>{problem}</BlankProblem>}
    </>
  );
}

function BlankProblem({ id, children }: { id: string; children: string }) {
  return (
    <span id={id} className={styles.problem} role="alert">
      {` ${children} `}
    </span>
  );
}
