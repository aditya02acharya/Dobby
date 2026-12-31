import { Link } from "@tanstack/react-router";
import type { JobDetail, Minor, Passage as Compared, Spot } from "@/api/contract";
import type { JobSearch } from "@/app/search";
import { TextButton } from "@/components/Button";
import { hostOf } from "@/lib/sites";
import { count } from "@/lib/time";
import { hasFound } from "../bench/FoundSoFar";
import { isMade } from "../brief/standing";
import { useProof } from "../proof";
import { useDeciding } from "./deciding";
import styles from "./Digest.module.css";
import { isFindable, placeWords, todoKey } from "./spots";

/** One line of the column: what it is, a word on it, and where a press leads. */
interface Look {
  key: string;
  head: string;
  short: string;
  spot: Spot | null;
  covers: readonly string[];
}

/**
 * What to look at: places first, then what is worth knowing and has none. A fault is Dobby's to put
 * right, so it stands in the list of what Dobby has to do, and here only when its note has no place.
 */
export function useLooks(): Look[] {
  const { job } = useProof();
  const { digest } = useDeciding();
  const faults = digest.still_to_do.flatMap(({ names, note, spots }, entry) =>
    names.flatMap((name, at): Look[] => {
      const spot = spots[at] ?? spots[0];
      if (!spot) return [];
      const isToldThere = isFindable(job, spot) && spot.kind !== "file";
      return note === "" || isToldThere ? [] : [{ key: todoKey(entry, at), head: name, short: note, spot, covers: [] }];
    }),
  );
  const places = digest.look_at.map(({ head, short, spot, covers }, at): Look => ({ key: `look${at}`, head, short, spot, covers }));
  const all = [...faults, ...places.filter(({ spot }) => spot !== null), ...places.filter(({ spot }) => spot === null)];
  return all.filter((look, at) => all.findIndex(({ head, short }) => head === look.head && short === look.short) === at);
}

/**
 * What the right column has while nothing is chosen: how many places to look at with what to compare
 * for the open question, whether something was found that the work does not show, and what is only told.
 */
export function useBeside(): { looks: number; found: boolean; minor: number } {
  const { job, ended } = useProof();
  const { at, digest } = useDeciding();
  const looks = useLooks().length;
  return { looks: (at?.passages.length ?? 0) + looks, found: !ended && isMade(job) && hasFound(job), minor: digest.minor.length };
}

/** What the right column is called while nothing is chosen, on the button that opens it. "" when there is nothing in it. */
export function useBesideName(): string {
  const { job } = useProof();
  const { looks, found, minor } = useBeside();
  if (looks > 0) return "Look at";
  if (minor > 0 || found) return "What it found";
  return job.sources.length > 0 ? count(job.sources.length, "source") : "";
}

/** The right column when nothing is chosen: what to compare for the open question, where to look, and what is only told. */
export function Looks() {
  const { at, digest } = useDeciding();
  const looks = useLooks();
  const passages = at?.passages ?? [];
  return (
    <>
      {passages.length > 0 && (
        <ul className={styles.passages} aria-label="What to compare">
          {passages.map((passage) => (
            <Beside key={`${passage.title} ${passage.text}`} passage={passage} />
          ))}
        </ul>
      )}
      {looks.length > 0 && (
        <section className={styles.looks} {...(at && { "aria-label": "Also look at" })} data-after={passages.length > 0 || undefined}>
          {at && <h3>Also look at</h3>}
          <ul>
            {looks.map((look) => (
              <li key={look.key}>
                <Jump look={look} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {digest.minor.length > 0 && <Smaller things={digest.minor} />}
    </>
  );
}

function Jump({ look: { key, head, short, spot, covers } }: { look: Look }) {
  const { job, go, open } = useProof();
  const { show } = useDeciding();
  const isThere = spot !== null && isFindable(job, spot);
  const where = spot && !isThere ? placeWords(spot) : "";
  const more = [short, where !== head && where].filter(Boolean).join(" ");
  const words = (
    <>
      {head && <b dir="auto">{head}</b>}
      {more && <span dir="auto">{more}</span>}
    </>
  );
  const record = recordOf(job, covers);
  if (isThere) {
    return (
      <button type="button" onClick={() => show(key, spot)}>
        {words}
      </button>
    );
  }
  if (record === null) return <p>{words}</p>;
  return (
    <button
      type="button"
      onClick={() => {
        go(record);
        if (!record.choice) open("evidence");
      }}
    >
      {words}
    </button>
  );
}

/** What stands behind something without a place, for those who want to know. */
function recordOf({ outcome, choices }: JobDetail, covers: readonly string[]): JobSearch | null {
  for (const each of covers) {
    const [kind, id = ""] = each.split(/:(.*)/s);
    if (kind === "claim") return { claim: Number(id) };
    if (kind === "why") {
      // How much something counts is put right on the sheet of the choice, at once and for nothing.
      const asked = outcome?.guesses.find(({ ref }) => ref === id)?.question_id ?? null;
      const choice = asked === null ? undefined : choices.find(({ question_id: question }) => question === asked);
      return choice ? { choice: choice.id, panel: undefined } : { why: id };
    }
    if (kind === "check") return { check: id };
  }
  return null;
}

/** One passage word for word, with the words that decide lit. */
function Beside({ passage: { title, about, text, lit, source_id: source, action_id: action, url } }: { passage: Compared }) {
  const { job, go } = useProof();
  const host = /^https?:/i.test(url) ? hostOf(url) : "";
  return (
    <li>
      <p dir="auto">
        {source ? <TextButton onClick={() => go({ source })}>{title}</TextButton> : <b>{title}</b>}
        {about && <span className="quiet small">{about}</span>}
      </p>
      {text && (
        <blockquote dir="auto">
          <Lit text={text} lit={lit} />
        </blockquote>
      )}
      {!text && host && (
        <a href={url} target="_blank" rel="noopener noreferrer">
          Open it yourself
        </a>
      )}
      {action && (
        <Link to="/jobs/$id/approve/$actionId" params={{ id: job.id, actionId: action }}>
          Read all of it
        </Link>
      )}
    </li>
  );
}

function Lit({ text, lit }: Pick<Compared, "text" | "lit">) {
  let from = 0;
  const parts = lit.toSorted(([one], [other]) => one - other).flatMap(([start, end]) => {
    const before = text.slice(from, start);
    from = end;
    return [before, <mark key={start}>{text.slice(start, end)}</mark>];
  });
  return [...parts, text.slice(from)];
}

/** Nothing anybody has to do. Each opens at what was found, exactly as it was written down. */
function Smaller({ things }: { things: readonly Minor[] }) {
  return (
    <details className={styles.smaller}>
      <summary>{`${count(things.length, "smaller thing")}, nothing to do`}</summary>
      <ul>
        {things.map(({ text, findings }) => {
          const exact = findings.filter((each) => each !== text);
          return (
            <li key={text} dir="auto">
              {exact.length === 0 ? (
                text
              ) : (
                <details>
                  <summary>{text}</summary>
                  {exact.map((each) => (
                    <p key={each} className="quiet">
                      {each}
                    </p>
                  ))}
                </details>
              )}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
