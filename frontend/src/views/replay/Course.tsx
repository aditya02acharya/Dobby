import { useId, useMemo, useState } from "react";
import type { JobDetail } from "@/api/contract";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { Stamp } from "@/components/Stamp";
import { clock, count, day, duration, past } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { goesOn } from "@/lib/words";
import { Band } from "./Band";
import styles from "./Course.module.css";
import type { Opened } from "./fold";
import { drawn, stageAt } from "./fold";
import { Found } from "./Found";
import { MadeOf, NeverWritten } from "./MadeOf";
import type { Pressing } from "./Press";
import type { Round, Stage } from "./stages";
import type { Moment } from "./story";
import { spanWords } from "./story";
import { Waited, WaitedInAll } from "./Stretch";
import { WentIn } from "./WentIn";

interface CourseProps extends Pressing {
  job: JobDetail;
  rounds: readonly Round[];
  moments: readonly Moment[];
}

/** Whatever works leaves an entry more often than this, in milliseconds. */
const LONG_SILENCE = 600_000;

const toggled = (some: ReadonlySet<number>, one: number) => new Set(some.has(one) ? [...some].filter((each) => each !== one) : [...some, one]);

/** The result in its versions, down the middle. Beside each: what went into it, and what the checks found. */
export function Course({ job, rounds, moments, at, choose }: CourseProps) {
  const [open, setOpen] = useState<Opened>({ rounds: new Set(), middles: new Set(), older: false });
  const now = useNow();
  const me = useSession().data?.person?.name;
  const { older, parts } = useMemo(() => drawn(rounds, open), [rounds, open]);
  // An address or the list of entries can lead behind the line. What was opened that way stays when its record is closed.
  if (older.some(({ stages }) => stageAt(stages, at))) setOpen({ ...open, older: true });
  const several = rounds.length > 1;
  const finds = rounds.some(({ stages }) => stages.some(({ made, findings, passed, notMade }) => findings.length + passed > 0 || (made.length > 0 && notMade.length > 0)));
  return (
    <section className={styles.course} aria-label="How the result came about">
      <div className={styles.heads} aria-hidden="true">
        <span>What went in</span>
        <span>What was made</span>
        {finds && <span>What the checks found</span>}
      </div>
      {older.length > 0 && (
        <p className={styles.older}>
          {spanWords("Round", 1, older.length)} <TextButton onClick={() => setOpen({ ...open, older: true })}>Show</TextButton>
        </p>
      )}
      {parts.map(({ round, stages, isFolded }, place) => {
        const began = day(round.at, now);
        const dated = (time: string) => `${day(time, now)}, ${clock(time)}`;
        const when = (time: string) => (day(time, now) === began ? clock(time) : dated(time));
        // Beside something from another day a bare clock would be read as that day's.
        const whenIn = ({ inputs, made, waits }: Stage) => ([...inputs, ...made].some((each) => day(each.at, now) !== began) || waits.some(({ from, to }) => day(to ?? from, now) !== began) ? dated : when);
        const isNewest = place === parts.length - 1;
        const opened = stageAt(stages.map(({ stage }) => stage), at);
        const isMerged = (stage: Stage) => isFolded || stages.some((each) => each.stage === stage && each.folded > 0);
        return (
          <section key={round.number} className={styles.round} data-folded={isFolded || undefined} aria-label={several ? `Round ${round.number}` : undefined}>
            <header>
              {several && <h2>{`Round ${round.number}`}</h2>}
              <span>{began}</span>
              {!isNewest && (
                <TextButton aria-expanded={!isFolded} onClick={() => setOpen({ ...open, rounds: toggled(open.rounds, round.number) })}>
                  {isFolded ? "Show in full" : "Show less"}
                  <span className="visually-hidden">{` of round ${round.number}`}</span>
                </TextButton>
              )}
            </header>
            <ol>
              {stages.map(({ stage, folded }) => (
                <li key={stage.from} className={styles.stage}>
                  {!isMerged(stage) && stage.waits[0] && <Waited wait={stage.waits[0]} job={job} me={me} when={whenIn(stage)} />}
                  <WentIn stage={stage} job={job} me={me} moments={moments} when={whenIn(stage)} at={at} choose={choose} />
                  <div className={styles.made}>
                    <MadeOf stage={stage} job={job} me={me} when={whenIn(stage)} at={at} choose={choose} isFolded={isFolded} />
                    {isNewest && stage === stages.at(-1)!.stage && round.ended && <NeverWritten job={job} tries={round.tries} />}
                    {isMerged(stage) && <WaitedInAll waits={stage.waits} me={me} />}
                    {folded > 0 && (
                      <p>
                        <TextButton onClick={() => setOpen({ ...open, middles: toggled(open.middles, round.number) })}>{`${count(folded, "step")} drawn as one. Show each`}</TextButton>
                      </p>
                    )}
                  </div>
                  <Found stage={stage} job={job} me={me} when={whenIn(stage)} at={at} choose={choose} isMerged={isMerged(stage)} isGoing={!round.ended && stage === stages.at(-1)!.stage} />
                  {stage === opened && <Band job={job} stage={stage} moments={moments} at={at!} choose={choose} />}
                </li>
              ))}
            </ol>
            {(isNewest || round.ended?.status !== "complete") && <End round={round} job={job} now={now} when={when} isNewest={isNewest} last={moments.at(-1)?.at} />}
          </section>
        );
      })}
    </section>
  );
}

interface EndProps {
  round: Round;
  job: JobDetail;
  now: number;
  when: (at: string) => string;
  isNewest: boolean;
  /** When the record last grew. */
  last: string | undefined;
}

/** How a round came out. Of the newest the stamp stands at the head of the page. */
function End({ round: { ended, at }, job, now, when, isNewest, last }: EndProps) {
  const id = useId();
  if (!ended) {
    // A job that rests says so where its line breaks off.
    if (!goesOn(job)) return null;
    return (
      <div className={styles.end}>
        <p>
          <b>Still at work</b>, {duration((now - Date.parse(at)) / 1000)} so far
          {last && now - Date.parse(last) > LONG_SILENCE && `. Nothing recorded since ${past(last, now)}`}
        </p>
      </div>
    );
  }
  // The stamp says the status, with which many headlines begin: "Partial: two are missing". Others only use the word.
  const says = ended.headline.replace(new RegExp(`^${ended.status}(?:[:,]\\s*|$)`, "i"), "");
  return (
    <div className={styles.end}>
      <div aria-labelledby={id} role="group">
        <span id={id}>{isNewest ? <b>Ended</b> : <Stamp job={ended} />}</span>
        <span className={styles.label}>
          <time dateTime={ended.at}>{when(ended.at)}</time>, {duration((Date.parse(ended.at) - Date.parse(at)) / 1000)} after it began
        </span>
        {says && <bdi dir="auto">{says.replace(/^./u, (first) => first.toUpperCase())}</bdi>}
      </div>
    </div>
  );
}
