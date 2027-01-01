import type { ReactNode } from "react";
import type { JobDetail } from "@/api/contract";
import { count } from "@/lib/time";
import { list, numberWord, phrase } from "@/lib/words";
import { capitalised } from "../job/sheet/decision/words";
import styles from "./Course.module.css";
import { few } from "./fold";
import type { Heard, Input, Reader, Reading as Read } from "./inputs";
import type { Moment } from "./story";
import type { Pressing } from "./Press";
import { Press } from "./Press";
import type { Stage } from "./stages";
import { useFew } from "./useFew";

/** So many files that somebody handed over are named. */
const MOST_FILES = 4;
/** Up to this many sources are named where no assistant read them. */
const FEW_SOURCES = 3;

interface WentInProps extends Pressing {
  stage: Stage;
  job: JobDetail;
  me: string | undefined;
  moments: readonly Moment[];
  /** The time of an entry, with its day where that is another one than the round began on. */
  when: (at: string) => string;
}

/** What had come in when the version beside it was made: words of people, material, what was read, what Dobby assumed. */
export function WentIn({ stage, job, me, moments, when, at, choose }: WentInProps) {
  // Getting stuck is nothing that came in. It stands on the line of the work.
  const inputs = stage.inputs.filter((each) => each.kind !== "stuck");
  const [shown, more] = useFew(inputs, (each) => "who" in each || each.kind === "open" || each.kind === "unanswered" || each.kind === "read");
  if (inputs.length === 0) return <div />;
  return (
    <ul className={styles.wentIn}>
      {shown.map((input) => (
        <li key={input.seq}>
          {input.kind === "read" ? (
            <Reading read={input} job={job} at={at} choose={choose} />
          ) : (
            <Press seq={input.seq} at={at} choose={choose}>
              <Words input={input} me={me} when={when} told={moments.find(({ seq }) => seq === input.seq)?.title ?? ""} />
            </Press>
          )}
        </li>
      ))}
      {more && <li>{more}</li>}
    </ul>
  );
}

function Words({ input, me, when, told }: { input: Exclude<Input, { kind: "read" | "stuck" }>; me: string | undefined; when: (at: string) => string; told: string }) {
  const time = when(input.at);
  const named = (name: string) => (name === me ? "You" : <bdi>{name}</bdi>);
  const who = "who" in input ? named(input.who) : null;
  switch (input.kind) {
    case "asked":
      return <Pair label={<>{who} asked, {time}</>} words={input.text} by="person" />;
    case "run":
      return <Pair label={`A run of standing work, ${time}`} words={input.text} by="person" />;
    case "wentOn":
      return <Pair label={<>{who} pressed Go on, {time}</>} words={input.text} />;
    case "said":
      return (
        <>
          <Pair label={<>{who} said, {time}</>} words={input.text} by="person" />
          {input.takenBack ? <span className={styles.label}>{input.takenBack.who ? <>{named(input.takenBack.who)} took it back, {when(input.takenBack.at)}</> : "Taken back"}</span> : input.heard && input.heard.read < input.heard.told && <span className={styles.label}>{unheard(input.heard)}</span>}
        </>
      );
    case "answered":
      return <Pair label={<><Asked question={input.question} />{who} answered, {time}</>} words={input.text} by="person" />;
    case "assumed":
      return <Pair label={<><Asked question={input.question} />Dobby assumed</>} words={input.text} by="dobby" />;
    case "open":
      return <Pair label="Dobby asks" words={input.question} />;
    case "unanswered":
      return <Pair label="Dobby asked, and nobody answered" words={input.question} />;
    case "material":
      return (
        <Pair
          label={<>{who} handed over</>}
          words={
            <>
              {input.names.slice(0, MOST_FILES).map((name) => (
                <bdi key={name}>{name}</bdi>
              ))}
              {input.names.length > MOST_FILES && <span>{`and ${input.names.length - MOST_FILES} more`}</span>}
            </>
          }
          by="person"
        />
      );
    case "disagreement":
      return (
        <>
          <Pair label={`Sources disagree: ${list(input.values, "or")}`} words={input.text} />
          {input.settled && <span className={styles.label}>Settled: <bdi>{input.settled}</bdi></span>}
        </>
      );
    case "sawItFail":
      return <span className={styles.words}>Dobby tried it and saw the fault</span>;
    case "other":
      return <Pair label={<>{who}, {time}</>} words={capitalised(told.startsWith(`${input.who} `) ? told.slice(input.who.length + 1) : told)} by="person" />;
  }
}

function unheard({ told, read }: Heard): string {
  if (told === 1) return "Waiting for the assistant to read it";
  return `Waiting for ${read === 0 ? `the ${numberWord(told).toLowerCase()}` : `${told - read} of ${told}`} assistants to read it`;
}

/** The question before what was said to it, without which "Yes" or "only those" says nothing. */
const Asked = ({ question }: { question: string }) => question && <bdi className={styles.asked}>{question}</bdi>;

function Pair({ label, words, by }: { label: ReactNode; words: ReactNode; by?: "person" | "dobby" }) {
  return (
    <>
      <span className={styles.label}>{label}</span>
      <span className={styles.words} data-by={by} dir="auto">
        {words}
      </span>
    </>
  );
}

/** What was read, by how many. Who read what is one press away, unless somebody is still at it or gave up. */
function Reading({ read: { seq, sources, readers }, job, at, choose }: Pressing & { read: Read; job: JobDetail }) {
  const assistants = readers.filter(({ title }) => title !== "");
  const lines = few(assistants.filter(({ doing, gaveUp }) => doing !== "" || gaveUp), ({ gaveUp }) => gaveUp);
  const unused = unusedOf(sources, job);
  const notes = [sources.length > 0 && assistants.length > 0 && `With ${helpersOf(assistants).toLowerCase()}`, unused > 0 && `${count(unused, "source")} not used`].filter(Boolean).join(". ");
  if (assistants.length === 0 && sources.length <= FEW_SOURCES) {
    return (
      <Press seq={seq} at={at} choose={choose}>
        <span className={styles.label}>Read</span>
        <span className={styles.words}>{list(sources.flatMap((id) => job.sources.find((each) => each.id === id)?.title ?? []))}</span>
      </Press>
    );
  }
  return (
    <div className={styles.reading}>
      <Press seq={seq} at={at} choose={choose}>
        <span>
          {readingWords(sources.length, assistants)}
          {notes && <span className={styles.label}>{notes}</span>}
        </span>
      </Press>
      {lines.length > 0 && (
        <ul>
          {lines.map((reader) => (
            <li key={reader.seq}>
              <Press seq={reader.seq} at={at} choose={choose}>
                <bdi>{reader.title}</bdi>
                <span className={styles.label}>{reader.gaveUp ? "Gave up" : phrase(reader.doing)}</span>
              </Press>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const helpersOf = (assistants: readonly Reader[]) => `${numberWord(assistants.length)} ${assistants.length === 1 ? "assistant" : "assistants"}`;

function readingWords(sources: number, assistants: readonly Reader[]): string {
  const goes = assistants.some(({ doing }) => doing !== "");
  if (sources === 0) return `${helpersOf(assistants)} ${goes ? "at work" : "helped"}`;
  return `Read ${count(sources, "source")}${goes ? " so far" : ""}`;
}

/** Sources on which no statement of the work rests. Where no statement stands in the work, the record cannot say. */
function unusedOf(sources: readonly string[], job: JobDetail): number {
  const used = new Set(job.claims.filter((each) => each.deliverable_ids.length > 0).flatMap((each) => each.evidence.map(({ source_id }) => source_id)));
  return used.size === 0 ? 0 : sources.filter((each) => !used.has(each)).length;
}
