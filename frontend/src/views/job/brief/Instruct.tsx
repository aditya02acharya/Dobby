import { useEffect, useRef, useState } from "react";
import type { CommandCreate, CommandTiming, Deliverable, LockedPassage, PlaceInput } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useAddMaterial } from "@/api/materials";
import { Button, TextButton } from "@/components/Button";
import { Choices, Tick } from "@/components/Field";
import { asMaterials, isOnItsWay, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { useDrop } from "@/components/material/useDrop";
import { Panel } from "@/components/Panel";
import { Problem } from "@/components/Said";
import { useDraft } from "@/lib/useDraft";
import { useIsPhone } from "@/lib/useMediaQuery";
import { assistantsOf, namedIn } from "../assistants/atWork";
import { GoOn } from "../bench/Tools";
import type { About } from "../proof";
import { useProof } from "../proof";
import { SaidShare } from "../rounds/SaidShare";
import { AFRESH, AS_BEFORE, FixedWords, Terms, termsOf } from "../rounds/Terms";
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
  const [terms, setTerms] = useState(AS_BEFORE);
  const [released, setReleased] = useState<readonly string[]>([]);
  /** The assistant it was ticked for. A name written later is another one. */
  const [onlyTo, setOnlyTo] = useState<string | null>(null);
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
  const ready = words.trim() !== "" || (ended ? about?.fromRound !== undefined && items.length === 0 : items.length > 0);
  const named = ended || about?.strandId ? undefined : namedIn(words, assistantsOf(job));
  const strandId = about?.strandId ?? (named?.id === onlyTo ? named?.id : undefined);
  const fixed = fixedIn(job.deliverables, about?.passage);
  const result = job.deliverables.find((each) => each.id === search.deliverable && each.current_version > 0) ?? job.deliverables.find((each) => each.current_version > 0);

  // On a phone the panel opens a moment after it was asked for, and a field that is hidden takes no caret.
  const inView = !useIsPhone() || search.panel === "instruct";
  const taken = useRef(0);
  const suggested = useRef("");
  useEffect(() => {
    if (!inView || asked === taken.current) return;
    taken.current = asked;
    // Words that were only suggested give way to others. What somebody wrote stays.
    if (about?.words && ["", suggested.current].includes(latest.current.trim())) {
      suggested.current = about.words;
      setWords(about.words);
    }
    form.current?.querySelector("textarea")?.focus();
  }, [asked, inView, about, setWords]);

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
    if (text === "" && !ended) return add.mutate(asMaterials(handed, ""), { onSuccess: sent });
    const command: CommandCreate = {
      kind: ended ? "revise" : "steer",
      text: ended && terms.afresh ? `${AFRESH} ${text}`.trim() : text,
      timing: ended ? "after_step" : timing,
      clause_id: about?.clauseId ?? null,
      deliverable_id: about?.deliverableId ?? null,
      passage: about?.passage ?? "",
      places: about?.places ?? [],
      materials: asMaterials(handed, text),
      releases: fixed.map(({ id }) => id).filter((id) => released.includes(id)),
      ...(ended ? { ...termsOf(terms), from_round: about?.fromRound ?? null } : { strand_id: strandId ?? null }),
    };
    send.mutate(command, {
      onSuccess: () => {
        // What was written while this was on its way is the next instruction.
        if (latest.current.trim() === text) clear();
        sent();
        instruct(null);
        setTiming("after_step");
        setTerms(AS_BEFORE);
        setReleased([]);
        setOnlyTo(null);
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
        {about && <Subject about={about} onDrop={() => instruct(null)} onChange={instruct} />}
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
            {named && <Tick label={`Only to ${named.title}`} checked={named.id === onlyTo} onChange={(event) => setOnlyTo(event.target.checked ? named.id : null)} />}
            <FixedWords passages={fixed} released={released} onChange={setReleased} />
            {ended && <Terms terms={terms} onChange={setTerms} />}
            {waiting && <p role="status">It is sent as soon as the files have arrived.</p>}
            <Button type="submit" look="ink" busy={busy} disabled={!ready}>
              {several > 1 ? `Send ${several} corrections` : ended ? `Start round ${job.round + 1}` : "Send"}
            </Button>
            {ended && result && <GoOn deliverable={result} version={result.current_version} words="Start a new job from this instead" />}
          </div>
        )}
        {(problem !== null || send.error || add.error) && <Problem error={send.error ?? add.error ?? new Error(problem ?? "")} />}
      </form>
      <SaidShare />
      <Ledger />
    </Panel>
  );
}

function Subject({ about, onDrop, onChange }: { about: About; onDrop: () => void; onChange: (about: About) => void }) {
  const { job } = useProof();
  const line = job.brief.clauses.find((clause) => clause.id === about.clauseId);
  const assistant = job.strands.find((strand) => strand.id === about.strandId);
  const only = about.places?.length === 1 ? about.places[0] : undefined;
  if (about.places && about.places.length > 1) return <Places places={about.places} onDrop={onDrop} onChange={(places) => onChange({ ...about, places })} />;
  return (
    <p className={styles.about}>
      {about.fromRound === undefined && <span className="quiet">{assistant ? "Only to " : "About "}</span>}
      {about.fromRound !== undefined && `From the result of round ${about.fromRound}.`}
      {assistant && `${assistant.title}.`}
      {line && `line ${line.number}`}
      {only && <span className={styles.place}>{only.words || placeWords(only)}</span>}
      {about.passage && <q>{about.passage}</q>} <TextButton onClick={onDrop}>Leave this out</TextButton>
      <GoesAlong places={about.places ?? []} />
    </p>
  );
}

/** Each correction by itself, with the one that was a slip to be left out. */
function Places({ places, onDrop, onChange }: { places: readonly PlaceInput[]; onDrop: () => void; onChange: (places: PlaceInput[]) => void }) {
  return (
    <div className={styles.about}>
      <ol className={styles.places} aria-label="What the corrections are about">
        {places.map((place) => {
          const words = place.words || placeWords(place);
          return (
            <li key={`${place.selector} ${place.path} ${place.cells} ${place.start} ${words}`}>
              <strong>{words}</strong>{" "}
              <TextButton aria-label={`Leave out: ${words}`} onClick={() => onChange(places.filter((each) => each !== place))}>
                Leave out
              </TextButton>
            </li>
          );
        })}
      </ol>
      <TextButton onClick={onDrop}>Leave all of them out</TextButton>
      <GoesAlong places={places} />
    </div>
  );
}

/** A page says what was done in it, and can say anything. It goes out in this person's name, so they can see it. */
function GoesAlong({ places }: { places: readonly PlaceInput[] }) {
  // Each place has the last things done until then, so the last one repeats what those before it have.
  const last = places.at(-1)?.steps ?? [];
  const steps = [...new Set(places.flatMap((place) => place.steps ?? []))].filter((step) => !last.includes(step)).concat(last);
  return steps.length > 0 && <span className={`${styles.steps} quiet`}>{`Goes along: ${steps.join("; ")}`}</span>;
}

/** The words that a person fixed, within what this is about or round it. */
function fixedIn(files: readonly Deliverable[], passage: string | undefined): LockedPassage[] {
  if (!passage) return [];
  const about = withoutMarks(passage);
  return files.flatMap(({ locked }) => locked).filter(({ text, removed }) => {
    const words = withoutMarks(text);
    return !removed && words !== "" && (words.includes(about) || about.includes(words));
  });
}

/** What is selected on the sheet has none of the marks of the stored text. */
const withoutMarks = (text: string): string => text.replaceAll(/\[\^c\d+\]|[*_`#>]/g, "").replaceAll(/\s+/g, " ").trim();

/** "lines 80 to 83 of rates.py", when what was pointed at has no words of its own. */
function placeWords({ path, start, end, cells }: PlaceInput): string {
  const lines = start ? (end && end !== start ? `lines ${start} to ${end}` : `line ${start}`) : cells;
  return [lines, path].filter(Boolean).join(" of ") || "what you pointed at";
}
