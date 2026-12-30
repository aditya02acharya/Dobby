import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { Clause } from "@/api/contract";
import { useEditClause } from "@/api/jobs";
import { useAddMaterial } from "@/api/materials";
import { useSession } from "@/api/session";
import { Button, TextButton } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { KeptForm } from "@/components/KeptForm";
import { asMaterials, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { Problem } from "@/components/Said";
import { useProof } from "../proof";
import styles from "./Brief.module.css";
import { checkMark, originMark } from "./standing";

/** One line of the brief: its number, its words, and a mark only for what is unusual. */
export function ClauseItem({ clause, onTakenOut }: { clause: Clause; onTakenOut: () => void }) {
  const { job, search, go, mayAct, ended, instruct } = useProof();
  const me = useSession().data?.person?.name;
  const [editing, setEditing] = useState(false);
  const [keeping, setKeeping] = useState(false);
  const edit = useEditClause(job.id);
  const isKept = clause.origin === "kept";
  const item = useRef<HTMLLIElement>(null);
  const selected = search.clause === clause.id;
  const standing = checkMark(clause, job);
  const marks = [standing, originMark(clause, me)].filter((mark) => mark !== null);

  useEffect(() => {
    if (selected) item.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  return (
    <li ref={item} className={styles.clause} data-selected={selected || undefined} data-origin={clause.origin}>
      <button
        type="button"
        data-pick
        className={styles.pick}
        aria-pressed={selected}
        // Why it is not met stands in the margin beside the work.
        onClick={() => go({ clause: selected ? undefined : clause.id, check: selected ? undefined : standing?.check?.id, ...(standing && { claim: undefined }) })}
      >
        <span className={styles.number}>{clause.number}</span>
        <span>
          {clause.text}
          {!clause.required && !isKept && <span className="quiet"> If there is room.</span>}
          {marks.map(({ words, tone }) => (
            <span key={words} className={styles.mark} data-tone={tone}>
              {words}
            </span>
          ))}
        </span>
      </button>
      {selected && clause.origin === "assumed" && clause.why && <p className={styles.reason}>{clause.why}</p>}
      {selected && mayAct && !editing && (
        <div className={styles.acts}>
          {clause.origin === "assumed" && (
            <Button size="lesser" busy={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { confirm: true } })}>
              That is right
            </Button>
          )}
          {/* What has ended is changed by going on with it, and not in the record of what was agreed. */}
          {!isKept && (
            <Button size="lesser" onClick={() => (ended ? instruct({ clauseId: clause.id }) : setEditing(true))}>
              Correct it
            </Button>
          )}
          {!ended && (
            <Button
              size="lesser"
              busy={edit.isPending}
              onClick={() => afterwards(edit.mutateAsync({ clauseId: clause.id, edit: { active: false } }), onTakenOut)}
            >
              {isKept ? "Not here" : "Take it out"}
            </Button>
          )}
          {isKept && clause.kept_by === me && (
            <Link to="/setup" search={{ part: "kept" }}>
              Change it
            </Link>
          )}
          {!isKept && clause.origin !== "assumed" && <TextButton onClick={() => setKeeping(true)}>Keep for other jobs</TextButton>}
          <Dialog open={keeping} onClose={() => setKeeping(false)} title="Keep a sentence for later jobs">
            <KeptForm from={{ text: clause.text, job: job.id }} onDone={() => setKeeping(false)} />
          </Dialog>
        </div>
      )}
      {editing && (
        <EditLine
          job={job.id}
          place={`line ${clause.id}`}
          text={clause.text}
          onSave={(text) => edit.mutateAsync({ clauseId: clause.id, edit: { text } })}
          onClose={() => setEditing(false)}
        />
      )}
      {edit.error && <Problem error={edit.error} />}
    </li>
  );
}

/** A line that no longer counts, for as long as somebody may have pressed the wrong button. */
export function TakenOut({ clause }: { clause: Clause }) {
  const { job } = useProof();
  const edit = useEditClause(job.id);
  return (
    <li className={styles.takenOut}>
      <p role="status">
        {`Line ${clause.number} is taken out. `}
        <TextButton disabled={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { active: true } })}>
          Put it back
        </TextButton>
      </p>
      {edit.error && <Problem error={edit.error} />}
    </li>
  );
}

export interface EditLineProps {
  job: string;
  /** Names the list of what is pasted here. */
  place: string;
  text: string;
  onSave: (text: string) => Promise<unknown>;
  onClose: () => void;
}

/** The words of a line, to rewrite where they stand. Enter saves, Escape gives up. What is pasted goes to the job's material. */
export function EditLine({ job, place, text, onSave, onClose }: EditLineProps) {
  const [words, setWords] = useState(text);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Error | null>(null);
  const add = useAddMaterial(job);
  const { items, hand } = useHanding(place);
  const changed = words.trim() !== text;
  const ready = words.trim() !== "" && (changed || items.length > 0) && !busy;

  const save = async () => {
    setBusy(true);
    setProblem(null);
    try {
      await hand.arrived();
      const handed = itemsAt(place);
      const lost = missing(handed);
      if (lost) throw new Error(lost);
      if (handed.length > 0) await add.mutateAsync(asMaterials(handed, words));
      hand.clear();
      if (changed) await onSave(words.trim());
      onClose();
    } catch (cause) {
      setProblem(cause as Error);
      setBusy(false);
    }
  };
  const giveUp = () => {
    for (const { key } of items) hand.remove(key);
    onClose();
  };

  return (
    <form
      className={styles.edit}
      onSubmit={(event) => {
        event.preventDefault();
        if (ready) void save();
      }}
    >
      <HandingField
        label="In your words"
        place={place}
        value={words}
        offersFiles={false}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here
        autoFocus
        onChange={setWords}
        onKeyDown={(event) => {
          // Enter and Escape also belong to the writing of Japanese, Chinese and Korean words.
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          } else if (event.key === "Escape") {
            event.stopPropagation();
            giveUp();
          }
        }}
      />
      <div className={styles.buttons}>
        <Button type="submit" size="lesser" busy={busy} disabled={!ready && !busy}>
          Save this line
        </Button>
        <Button size="lesser" onClick={giveUp}>
          Leave it
        </Button>
      </div>
      {problem && <Problem error={problem} />}
    </form>
  );
}
