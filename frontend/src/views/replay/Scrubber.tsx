import { Button } from "@/components/Button";
import { Gauge } from "@/components/Gauge";
import { formatMoney, percentOf } from "@/lib/money";
import styles from "./ReplayView.module.css";
import type { Moment } from "./story";

export interface ScrubberProps {
  moments: readonly Moment[];
  current: number;
  /** What the slider says of the place it is at. */
  words: string;
  spent: number;
  limit: string | null;
  onGo: (index: number) => void;
}

/** Along the foot, where the limits are in the job itself. Marks show where something turned. */
export function Scrubber({ moments, current, words, spent, limit, onGo }: ScrubberProps) {
  const last = moments.length - 1;
  return (
    <section className={styles.scrubber} aria-label="Go through the job">
      <div className={styles.steps}>
        <Button disabled={current === 0} onClick={() => onGo(current - 1)}>
          Back
        </Button>
        <Button look="ink" disabled={current === last} onClick={() => onGo(current + 1)}>
          Next
        </Button>
      </div>
      <div className={styles.track}>
        <span className={styles.marks} aria-hidden="true">
          {moments.map((moment, index) =>
            moment.turning ? <i key={moment.seq} style={{ left: `${(index / Math.max(1, last)) * 100}%` }} data-person={moment.by !== null || undefined} data-failed={moment.failed || undefined} /> : null,
          )}
        </span>
        <input
          type="range"
          min={0}
          max={last}
          value={current}
          aria-label="Moment"
          aria-valuetext={words}
          onChange={(event) => onGo(Number(event.target.value))}
        />
        <p className="quiet">{`${current + 1} of ${moments.length}`}</p>
      </div>
      <div className={styles.spent}>
        {limit !== null && <Gauge used={percentOf(spent, limit)} />}
        <p>
          <strong>{formatMoney(spent)}</strong> spent by then{limit !== null && ` of ${formatMoney(limit)}`}
        </p>
      </div>
    </section>
  );
}
