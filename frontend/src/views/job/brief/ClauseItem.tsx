import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { Clause } from "@/api/contract";
import { useEditClause, useRerunCheck } from "@/api/jobs";
import { useAddMaterial } from "@/api/materials";
import { useChangeCommand } from "@/api/rounds";
import { useSession } from "@/api/session";
import { Button, TextButton } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { KeptForm } from "@/components/KeptForm";
import { asMaterials, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { Problem } from "@/components/Said";
import { StandMark } from "@/components/StandMark";
import { useProof } from "../proof";
import { useDeciding } from "../digest/deciding";
import styles from "./Brief.module.css";
import type { LineStanding } from "./standing";
import { isGuess, isReadLater } from "./standing";

/** One line of what was asked for: how it stands as a mark, its number, its words, and under them only what the mark cannot say. */
export function ClauseItem({ line: { clause, state, checks, says }, onTakenOut }: { line: LineStanding; onTakenOut: () => void }) {
  const { job, search, go, mayAct, ended, instruct } = useProof();
  const { at } = useDeciding();
  const me = useSession().data?.person?.name;
  /** The words that the editing starts from. */
  const [editing, setEditing] = useState<string | null>(null);
  const [keeping, setKeeping] = useState(false);
  const edit = useEditClause(job.id);
  const isKept = clause.origin === "kept";
  const item = useRef<HTMLLIElement>(null);
  const selected = search.clause === clause.id;
  const isAsked = at?.clause_ids.includes(clause.id) ?? false;
  // Why it is not met stands in the margin beside the work.
  const check = checks.find(({ status }) => status === "failed" || status === "could_not_run");

  useEffect(() => {
    if (selected) item.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  return (
    <li ref={item} className={styles.clause} data-selected={selected || undefined} data-asked={isAsked || undefined} data-guess={isGuess(clause) || undefined}>
      <button
        type="button"
        data-pick
        className={styles.pick}
        aria-pressed={selected}
        onClick={() => go({ clause: selected ? undefined : clause.id, check: selected ? undefined : check?.id, ...(check && { claim: undefined }) })}
      >
        <StandMark state={state} />
        <span className={styles.number}>{clause.number}</span>
        <span>
          <span className={styles.cut} dir="auto">
            {clause.text}
          </span>
          {says.map(({ words, tone }) => (
            <span key={words} className={`${styles.says} ${styles.cut}`} data-tone={tone} dir="auto">
              {words}
            </span>
          ))}
        </span>
      </button>
      {selected && isGuess(clause) && clause.why && <p className={styles.reason}>{clause.why}</p>}
      {selected && editing === null && clause.changed_by.map((change) => <Later key={change.command_id} clause={clause} change={change} onReword={(words) => setEditing(words)} />)}
      {selected && mayAct && editing === null && (
        <div className={styles.acts}>
          {(isGuess(clause) || (isReadLater(clause) && !ended)) && (
            <Button size="lesser" busy={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { confirm: true } })}>
              That is right
            </Button>
          )}
          {/* What has ended is changed by going on with it, and not in the record of what was agreed. */}
          {/* Where somebody said something about it since, "Reword the line" stands with their words. */}
          {!isKept && clause.changed_by.length === 0 && (
            <Button size="lesser" onClick={() => (ended ? instruct({ clauseId: clause.id }) : setEditing(clause.text))}>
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
          <CheckAgain clause={clause} />
          {!isKept && clause.origin !== "assumed" && <TextButton onClick={() => setKeeping(true)}>Keep for other jobs</TextButton>}
          <Dialog open={keeping} onClose={() => setKeeping(false)} title="Keep a sentence for later jobs">
            <KeptForm from={{ text: clause.text, job: job.id }} onDone={() => setKeeping(false)} />
          </Dialog>
        </div>
      )}
      {editing !== null && (
        <EditLine
          job={job.id}
          place={`line ${clause.id}`}
          text={clause.text}
          start={editing}
          onSave={(text) => edit.mutateAsync({ clauseId: clause.id, edit: { text } })}
          onClose={() => setEditing(null)}
        />
      )}
      {edit.error && <Problem error={edit.error} />}
    </li>
  );
}

/** What somebody said about a line since. It counts more than the line until one of these is pressed. */
function Later({ clause, change, onReword }: { clause: Clause; change: Clause["changed_by"][number]; onReword: (words: string) => void }) {
  const { job, mayAct, ended, instruct } = useProof();
  const edit = useEditClause(job.id);
  const command = useChangeCommand(job.id);
  const error = edit.error ?? command.error;
  const words = change.suggestion || clause.text;
  const me = useSession().data?.person?.name;
  const by = job.commands.find(({ id }) => id === change.command_id)?.by;
  return (
    <div className={styles.later}>
      <p>
        {by === undefined || by === me ? "You" : by} said: <q>{change.words}</q>
      </p>
      {mayAct && (
        <p className={styles.laterVerbs}>
          <TextButton onClick={() => (ended ? instruct({ clauseId: clause.id, words }) : onReword(words))}>Reword the line</TextButton>
          <TextButton disabled={edit.isPending} onClick={() => edit.mutate({ clauseId: clause.id, edit: { unchanged_by: change.command_id } })}>
            It does not concern this line
          </TextButton>
          <TextButton disabled={command.isPending} onClick={() => command.mutate({ commandId: change.command_id, withdrawn: true })}>
            Take it back
          </TextButton>
        </p>
      )}
      {error && <Problem error={error} />}
    </div>
  );
}

/** Once a job has ended nothing is judged again by itself, for example after somebody said what does not concern a line. */
function CheckAgain({ clause }: { clause: Clause }) {
  const { job, mayAct, ended } = useProof();
  const rerun = useRerunCheck(job.id);
  const open = job.checks.find((check) => check.clause_id === clause.id && (check.status === "stale" || check.status === "not_run"));
  if (!mayAct || !ended || !open) return null;
  return (
    <>
      {/* The job goes back to its checks for any one of them, and makes all that are due. */}
      <Button size="lesser" busy={rerun.isPending} onClick={() => rerun.mutate(open.id)}>
        Check it again
      </Button>
      {rerun.error && <Problem error={rerun.error} />}
    </>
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
  /** What stands in the field at first, where somebody has better words than the line. */
  start?: string;
  onSave: (text: string) => Promise<unknown>;
  onClose: () => void;
}

/** The words of a line, to rewrite where they stand. Enter saves, Escape gives up. What is pasted goes to the job's material. */
export function EditLine({ job, place, text, start = text, onSave, onClose }: EditLineProps) {
  const [words, setWords] = useState(start);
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
