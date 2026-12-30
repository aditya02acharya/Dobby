import { Link } from "@tanstack/react-router";
import type { Person, StandingWork } from "@/api/contract";
import { When } from "@/components/When";
import { triggerWords } from "@/lib/schedule";
import { tellsWords } from "@/lib/standing";
import { future } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import styles from "./Timetable.module.css";

export interface TimetableProps {
  works: readonly StandingWork[];
  open: string | undefined;
  people: readonly Person[];
  me: Person | null;
}

const placeOf = ({ active, next_run_at: next }: StandingWork) => (active ? (next === null ? 2 : 1) : 3);

/** What runs next comes first. Work that is called for has no time, and what is off comes last. */
export function inOrder(works: readonly StandingWork[]): StandingWork[] {
  return works.toSorted((a, b) => placeOf(a) - placeOf(b) || (a.next_run_at ?? "").localeCompare(b.next_run_at ?? "") || a.title.localeCompare(b.title));
}

export function Timetable({ works, open, people, me }: TimetableProps) {
  const now = useNow();
  return (
    <ol className={styles.timetable} aria-label="Standing work, by when it runs next">
      {inOrder(works).map((work) => (
        <li key={work.id} className={styles.entry} data-off={!work.active || undefined} data-open={work.id === open || undefined}>
          <NextTime work={work} now={now} />
          <div className={styles.what}>
            <h2>
              <Link to="/standing" search={{ work: work.id }} aria-current={work.id === open ? "true" : undefined}>
                {work.title}
              </Link>
            </h2>
            <p>{work.active || !work.end_reason ? `${triggerWords(work.trigger)}.` : work.end_reason}</p>
            <p className="quiet small">
              {work.last_run_at ? (
                <>
                  Last run <When at={work.last_run_at} />
                  {work.last_change && `: ${work.last_change}`}.
                </>
              ) : (
                "It has not run yet."
              )}
              {work.active && ` Tells ${tellsWords(work, people, me).replace(/^You/, "you")}.`}
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

function NextTime({ work, now }: { work: StandingWork; now: number }) {
  if (!work.active) return <p className={styles.time}>Off</p>;
  if (work.next_run_at === null) return <p className={styles.time}>{work.trigger.kind === "webhook" ? "When called" : "No next run"}</p>;
  const [date = "", clock = ""] = future(work.next_run_at, now).split(/ at |, /);
  // A page is looked at then. Work only follows when it has changed.
  const words = work.trigger.kind === "page_change" ? `looks ${date}` : date;
  return (
    <p className={styles.time}>
      <strong>{clock}</strong>
      <span>{words.charAt(0).toUpperCase() + words.slice(1)}</span>
    </p>
  );
}
