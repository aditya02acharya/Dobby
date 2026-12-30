import { useEffect, useRef, useState } from "react";
import type { Clause } from "@/api/contract";
import { useEditClause } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { TextArea } from "@/components/Field";
import { PatchStrip } from "@/components/Patches";
import { Problem, Said } from "@/components/Said";
import { originWords } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Brief.module.css";
import { CheckLine } from "./CheckLine";

/** One line of the brief: its number, words, origin and checks. A failure is always open. */
export function ClauseItem({ clause }: { clause: Clause }) {
  const { job, search, go, mayAct, ended, instruct } = useProof();
  const [editing, setEditing] = useState(false);
  const edit = useEditClause(job.id);
  const item = useRef<HTMLLIElement>(null);
  const selected = search.clause === clause.id;
  const assumed = clause.origin === "assumed";
  const checks = job.checks.filter((check) => check.clause_id === clause.id);
  const shown = selected ? checks : checks.filter((check) => check.status === "failed" || check.status === "could_not_run");
  const canEdit = mayAct && !ended;
  const became = edit.variables?.edit;

  useEffect(() => {
    if (selected) item.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const change = (text: string) =>
    edit.mutate({ clauseId: clause.id, edit: { text } }, { onSuccess: () => setEditing(false) });

  return (
    <li ref={item} className={styles.clause} data-selected={selected || undefined} data-origin={clause.origin}>
      <button
        type="button"
        data-pick
        className={styles.pick}
        aria-pressed={selected}
        onClick={() => go({ clause: selected ? undefined : clause.id, check: undefined })}
      >
        <span className={styles.number}>{clause.number}</span>
        <span>
          {clause.text}
          {!clause.required && <span className="quiet"> If there is room.</span>}
        </span>
      </button>
      <div className={styles.meta}>
        {originWords[clause.origin] && <span className={assumed ? "pencil" : "ink"}>{originWords[clause.origin]}</span>}
        {checks.length > 0 ? <PatchStrip checks={checks} ended={ended} /> : <span className="quiet">No check planned yet</span>}
      </div>

      {assumed && canEdit && !editing && (
        <div className={styles.acts}>
          <Button size="lesser" busy={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { confirm: true } })}>
            Confirm
          </Button>
          <Button size="lesser" onClick={() => setEditing(true)}>
            Correct it
          </Button>
        </div>
      )}
      {edit.error && <Problem error={edit.error} />}
      {edit.isSuccess && !editing && became?.active !== false && (
        <Said>{became?.confirm ? `You confirmed line ${clause.number}.` : `Line ${clause.number} is now in your words.`}</Said>
      )}
      {editing && <EditLine text={clause.text} busy={edit.isPending} onSave={change} onCancel={() => setEditing(false)} />}

      {shown.length > 0 && (
        <ul className={styles.checks}>
          {shown.map((check) => (
            <CheckLine key={check.id} check={check} />
          ))}
        </ul>
      )}
      {selected && (
        <div className={styles.more}>
          {clause.how_checked && <p className="quiet">{clause.how_checked}</p>}
          {canEdit && !editing && (
            <p className={styles.verbs}>
              {!assumed && <TextButton onClick={() => setEditing(true)}>Change this line</TextButton>}
              <TextButton onClick={() => instruct({ clauseId: clause.id })}>Instruct about it</TextButton>
              <TextButton disabled={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { active: false } })}>
                Withdraw it
              </TextButton>
            </p>
          )}
        </div>
      )}
    </li>
  );
}

export interface EditLineProps {
  text: string;
  label?: string;
  save?: string;
  busy: boolean;
  onSave: (text: string) => void;
  onCancel: () => void;
}

/** The words of a line, to rewrite where they stand. Enter saves, Escape gives up. */
export function EditLine({ text, label = "In your words", save = "Save this line", busy, onSave, onCancel }: EditLineProps) {
  const [words, setWords] = useState(text);
  const ready = words.trim() !== "" && words.trim() !== text;
  return (
    <form
      className={styles.edit}
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !busy) onSave(words.trim());
      }}
    >
      <TextArea
        label={label}
        value={words}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here
        autoFocus
        onChange={(event) => setWords(event.target.value)}
        onKeyDown={(event) => {
          // Enter and Escape also belong to the writing of Japanese, Chinese and Korean words.
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          } else if (event.key === "Escape") {
            event.stopPropagation();
            onCancel();
          }
        }}
      />
      <div className={styles.buttons}>
        <Button type="submit" size="lesser" busy={busy} disabled={!ready}>
          {save}
        </Button>
        <Button size="lesser" onClick={onCancel}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
