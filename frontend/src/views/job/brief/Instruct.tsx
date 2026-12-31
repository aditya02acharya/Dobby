import { useEffect, useRef, useState } from "react";
import type { CommandCreate, CommandTiming, PlaceInput } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useAddMaterial } from "@/api/materials";
import { Button, TextButton } from "@/components/Button";
import { Choices } from "@/components/Field";
import { asMaterials, isOnItsWay, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { useDrop } from "@/components/material/useDrop";
import { Panel } from "@/components/Panel";
import { Problem } from "@/components/Said";
import { useDraft } from "@/lib/useDraft";
import { useIsPhone } from "@/lib/useMediaQuery";
import type { About } from "../proof";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";
import { Ledger } from "./Ledger";

const timings = [
  { value: "after_step", label: "After this step" },
  { value: "now", label: "Now, and drop what it is doing" },
] as const satisfies readonly { value: CommandTiming; label: string }[];

/** The list of what goes with the next words for a job. */
export const toldAt = (job: string) => `tell ${job}`;

/**
 * The one field for everything that is not about one thing, under the brief. Words and files go
 * together. What was said is kept as a ledger: what it was, and what became of it.
 */
export function Instruct({ asked }: { asked: number }) {
  const { job, search, open, ended, about, instruct } = useProof();
  const [words, setWords, clear] = useDraft(`instruct ${job.id}`);
  const place = toldAt(job.id);
  const { items, hand } = useHanding(place);
  const [timing, setTiming] = useState<CommandTiming>("after_step");
  const [writing, setWriting] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const send = useSendCommand(job.id);
  const add = useAddMaterial(job.id);
  const form = useRef<HTMLFormElement>(null);
  const latest = useRef(words);
  useEffect(() => {
    latest.current = words;
  });
  const over = useDrop(hand);
  const wide = writing || words !== "" || about !== null || items.length > 0;
  const several = about?.places?.length ?? 0;
  const busy = send.isPending || add.isPending || waiting;
  // A job at work takes a file without a word. One that has ended needs to know what to do with it.
  const ready = words.trim() !== "" || (items.length > 0 && !ended);

  // On a phone the panel opens a moment after it was asked for, and a field that is hidden takes no caret.
  const inView = !useIsPhone() || search.panel === "instruct";
  const taken = useRef(0);
  useEffect(() => {
    if (!inView || asked === taken.current) return;
    taken.current = asked;
    form.current?.querySelector("textarea")?.focus();
  }, [asked, inView]);

  const sent = () => {
    hand.clear();
    setProblem(null);
  };
  const submit = () => {
    if (!ready || busy) return;
    const handed = itemsAt(place);
    const lost = missing(handed);
    setProblem(lost);
    if (lost) return;
    if (handed.some(isOnItsWay)) {
      setWaiting(true);
      void hand.arrived().then(() => {
        setWaiting(false);
        submit();
      });
      return;
    }
    const text = latest.current.trim();
    if (text === "") return add.mutate(asMaterials(handed, ""), { onSuccess: sent });
    const command: CommandCreate = {
      kind: ended ? "revise" : "steer",
      text,
      timing: ended ? "after_step" : timing,
      clause_id: about?.clauseId ?? null,
      deliverable_id: about?.deliverableId ?? null,
      passage: about?.passage ?? "",
      places: about?.places ?? [],
      materials: asMaterials(handed, text),
    };
    send.mutate(command, {
      onSuccess: () => {
        // What was written while this was on its way is the next instruction.
        if (latest.current.trim() === command.text) clear();
        sent();
        instruct(null);
        setTiming("after_step");
      },
    });
  };

  return (
    <Panel title={ended ? "Go on with this job" : "Tell Dobby"} open={search.panel === "instruct"} onClose={() => open(undefined)} className={styles.dock}>
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- it only grows while something in it has focus */}
      <form
        ref={form}
        className={styles.form}
        data-wide={wide || undefined}
        data-over={over || undefined}
        onFocus={() => setWriting(true)}
        onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setWriting(false)}
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {about && <Subject about={about} onDrop={() => instruct(null)} />}
        <HandingField
          label={<span className="visually-hidden">What should be different?</span>}
          placeholder={ended && items.length > 0 ? "Say what to do with it, to go on" : "What should be different?"}
          rows={1}
          place={place}
          value={words}
          offersFiles={wide}
          onChange={setWords}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
              event.preventDefault();
              submit();
            }
          }}
        />
        {wide && (
          <div className={styles.send}>
            {!ended && job.status !== "paused" && words.trim() !== "" && (
              <Choices legend="When" hideLegend value={timing} options={timings} onChange={setTiming} />
            )}
            {job.status === "paused" && <p className="quiet small">It stays paused, and reads this when it goes on.</p>}
            {waiting && <p role="status">It is sent as soon as the files have arrived.</p>}
            <Button type="submit" look="ink" busy={busy} disabled={!ready}>
              {several > 1 ? `Send ${several} corrections` : ended ? "Go on with this" : "Send"}
            </Button>
          </div>
        )}
        {(problem !== null || send.error || add.error) && <Problem error={send.error ?? add.error ?? new Error(problem ?? "")} />}
      </form>
      <Ledger />
    </Panel>
  );
}

function Subject({ about, onDrop }: { about: About; onDrop: () => void }) {
  const { job } = useProof();
  const line = job.brief.clauses.find((clause) => clause.id === about.clauseId);
  // Each place has the last things done until then, so the last one repeats what those before it have.
  const last = about.places?.at(-1)?.steps ?? [];
  const steps = [...new Set(about.places?.flatMap((place) => place.steps ?? []))].filter((step) => !last.includes(step)).concat(last);
  return (
    <p className={styles.about}>
      <span className="quiet">About </span>
      {line && `line ${line.number}`}
      {about.places?.map((place, index, { length }) => (
        <span key={`${place.selector} ${place.path} ${place.cells} ${place.start}`} className={styles.place}>
          {length > 1 && `${index + 1}. `}
          {place.words || placeWords(place)}
        </span>
      ))}
      {about.passage && <q>{about.passage}</q>} <TextButton onClick={onDrop}>Leave this out</TextButton>
      {/* A page says what was done in it, and can say anything. It goes out in this person's name, so they can see it. */}
      {steps.length > 0 && <span className={`${styles.steps} quiet`}>{`Goes along: ${steps.join("; ")}`}</span>}
    </p>
  );
}

/** "lines 80 to 83 of rates.py", when what was pointed at has no words of its own. */
function placeWords({ path, start, end, cells }: PlaceInput): string {
  const lines = start ? (end && end !== start ? `lines ${start} to ${end}` : `line ${start}`) : cells;
  return [lines, path].filter(Boolean).join(" of ") || "what you pointed at";
}
