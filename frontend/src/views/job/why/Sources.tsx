import type { Conflict, Digest, Source } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { count } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { useDeciding } from "../digest/deciding";
import { useProof } from "../proof";
import { Few } from "./Few";
import { sourceWords } from "./Passage";
import type { Used } from "./sourceGroups";
import { groupsOf } from "./sourceGroups";
import styles from "./Sources.module.css";

const MOST = 8;

/** What the page tells already. What it asks and lists of these stands on it only once the job has ended. */
const toldIn = ({ asks, still_to_do: toDo, look_at: places, minor }: Digest, ended: boolean) =>
  new Set([...(ended ? [...asks, ...toDo] : []), ...places, ...minor].flatMap(({ covers }) => covers));

/** Everything the job has read, by what it does for the work: where it disagrees, what the statements rest on, and the rest. */
export function Sources() {
  const { job, earlier, ended } = useProof();
  const { digest } = useDeciding();
  const told = toldIn(digest, ended);
  const conflicts = job.conflicts.filter(({ id }) => !told.has(`conflict:${id}`));
  // Which statements stood in an earlier version, nobody recorded.
  const { used, others } = earlier ? { used: [], others: job.sources.toReversed() } : groupsOf(job);
  return (
    <div className={styles.groups}>
      {conflicts.length > 0 && (
        <section>
          <h4>They disagree</h4>
          <ul className={styles.conflicts}>
            {conflicts.map((conflict) => (
              <Disagreeing key={conflict.id} conflict={conflict} />
            ))}
          </ul>
        </section>
      )}
      {used.length > 0 && (
        <section>
          <h4>The work rests on</h4>
          <ul className={styles.used}>
            <Few of={used} most={MOST}>
              {(each) => <InUse key={each.source.id} used={each} />}
            </Few>
          </ul>
        </section>
      )}
      {used.length === 0 ? (
        <List sources={others} />
      ) : (
        others.length > 0 && (
          <details>
            <summary>{`Also read: ${others.length}`}</summary>
            <List sources={others} />
          </details>
        )
      )}
    </div>
  );
}

function InUse({ used: { source, statements, short } }: { used: Used }) {
  return (
    <li>
      <Title source={source} />
      <span className="small">
        {count(statements, "statement")}
        {short > 0 && <b>{short === statements ? ", not fully supported" : `, ${short} not fully supported`}</b>}
      </span>
    </li>
  );
}

/** What each of them says, and how it was settled. */
function Disagreeing({ conflict: { summary, positions, resolved, resolution } }: { conflict: Conflict }) {
  const { job } = useProof();
  return (
    <li>
      <p dir="auto">{summary}</p>
      <ul>
        {positions.map(({ value, source_id: id, deliverable_id: file, note }) => {
          const source = job.sources.find((each) => each.id === id);
          return (
            <li key={`${id} ${file} ${value}`}>
              <b dir="auto">{value}</b>
              {source ? <Title source={source} /> : <span dir="auto">{job.deliverables.find((each) => each.id === file)?.title}</span>}
              {note && (
                <span className="quiet small" dir="auto">
                  {note}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <p dir="auto">{resolved ? resolution : "Not settled."}</p>
    </li>
  );
}

function List({ sources }: { sources: readonly Source[] }) {
  const now = useNow();
  return (
    <ul className={styles.list}>
      {sources.map((source) => (
        <li key={source.id}>
          <Title source={source} />
          <span className="quiet small">{sourceWords(source, "", now)}</span>
        </li>
      ))}
    </ul>
  );
}

function Title({ source }: { source: Source }) {
  const { go } = useProof();
  return (
    <TextButton dir="auto" onClick={() => go({ source: source.id })}>
      {source.title}
    </TextButton>
  );
}
