import { clock, day } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import styles from "./ReplayView.module.css";
import type { Moment } from "./story";

/** Entries of the record as they were made, for whoever wants the last detail. */
export function Entries({ moments, at, choose }: { moments: readonly Moment[]; at: number | undefined; choose: (seq: number | undefined) => void }) {
  const now = useNow();
  return (
    <ol className={styles.moments} aria-label="Entries of the record">
      {moments.map((moment, index) => {
        const date = day(moment.at, now);
        return (
          <li key={moment.seq}>
            {date !== day(moments[index - 1]?.at ?? now, now) && <h4>{date}</h4>}
            <button type="button" aria-pressed={moment.seq === at} onClick={() => choose(moment.seq === at ? undefined : moment.seq)}>
              <time dateTime={moment.at}>{clock(moment.at)}</time>
              <span className={moment.guess ? "pencil" : undefined}>{moment.title}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
