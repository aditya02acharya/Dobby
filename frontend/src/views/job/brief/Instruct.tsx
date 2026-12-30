import { useEffect, useRef, useState } from "react";
import type { CommandCreate, CommandTiming } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { Button, TextButton } from "@/components/Button";
import { Choices, TextArea } from "@/components/Field";
import { Panel } from "@/components/Panel";
import { Problem } from "@/components/Said";
import { useDraft } from "@/lib/useDraft";
import type { About } from "../proof";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";
import { Ledger } from "./Ledger";

const timings = [
  { value: "after_step", label: "After this step" },
  { value: "now", label: "Now, and drop what it is doing" },
] as const satisfies readonly { value: CommandTiming; label: string }[];

/**
 * Where the person tells the job something, under the brief. It never covers the evidence or the
 * limits. What was said is kept as a ledger: what it was, and what became of it.
 */
export function Instruct({ asked }: { asked: number }) {
  const { job, search, open, ended, about, instruct } = useProof();
  const [words, setWords, clear] = useDraft(`instruct ${job.id}`);
  const [timing, setTiming] = useState<CommandTiming>("after_step");
  const [writing, setWriting] = useState(false);
  const send = useSendCommand(job.id);
  const form = useRef<HTMLFormElement>(null);
  const latest = useRef(words);
  useEffect(() => {
    latest.current = words;
  });
  const wide = writing || words !== "" || about !== null;

  useEffect(() => {
    if (asked > 0) form.current?.querySelector("textarea")?.focus();
  }, [asked]);

  const submit = () => {
    if (!words.trim() || send.isPending) return;
    const command: CommandCreate = {
      kind: ended ? "revise" : "steer",
      text: words.trim(),
      timing: ended ? "after_step" : timing,
      clause_id: about?.clauseId ?? null,
      deliverable_id: about?.deliverableId ?? null,
      passage: about?.passage ?? "",
      places: about?.place ? [about.place] : [],
    };
    send.mutate(command, {
      onSuccess: () => {
        // What was written while this was on its way is the next instruction.
        if (latest.current.trim() === command.text) clear();
        instruct(null);
        setTiming("after_step");
      },
    });
  };

  return (
    <Panel
      title={ended ? "Ask for a revision" : "Instruct"}
      open={search.panel === "instruct"}
      onClose={() => open(undefined)}
      className={styles.dock}
    >
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- it only grows while something in it has focus */}
      <form
        ref={form}
        className={styles.form}
        data-wide={wide || undefined}
        onFocus={() => setWriting(true)}
        onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setWriting(false)}
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {about && <Subject about={about} onDrop={() => instruct(null)} />}
        <TextArea
          label={<span className="visually-hidden">{ended ? "What should change?" : "What should Dobby do differently?"}</span>}
          placeholder={ended ? "What should change?" : "What should Dobby do differently?"}
          rows={1}
          value={words}
          onChange={(event) => setWords(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              submit();
            }
          }}
        />
        {wide && (
          <div className={styles.send}>
            {!ended && job.status !== "paused" && (
              <Choices legend="When" hideLegend value={timing} options={timings} onChange={setTiming} />
            )}
            {job.status === "paused" && <p className="quiet small">It stays paused, and reads this when it goes on.</p>}
            {ended && <p className="quiet small">Dobby goes on from what it has. The same limits hold.</p>}
            <Button type="submit" look="ink" busy={send.isPending} disabled={!words.trim()}>
              {ended ? "Send this revision" : "Send this instruction"}
            </Button>
          </div>
        )}
        {send.error && <Problem error={send.error} />}
      </form>
      <Ledger />
    </Panel>
  );
}

function Subject({ about, onDrop }: { about: About; onDrop: () => void }) {
  const { job } = useProof();
  const line = job.brief.clauses.find((clause) => clause.id === about.clauseId);
  return (
    <p className={styles.about}>
      <span className="quiet">About </span>
      {line && `line ${line.number}`}
      {about.passage && <q>{about.passage}</q>} <TextButton onClick={onDrop}>Leave this out</TextButton>
    </p>
  );
}
