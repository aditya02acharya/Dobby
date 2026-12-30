import type { SpendSummary, TimeSummary } from "@/api/contract";
import { formatMoney, percentOf } from "@/lib/money";
import { duration } from "@/lib/time";
import styles from "./Gauge.module.css";

export interface GaugeProps {
  /** Percentages from 0 to 100. */
  used: number;
  /** Committed but not final, such as money held for calls in flight. Drawn hatched. */
  held?: number;
}

/** A bar without words of its own. It is hidden from screen readers, so say the numbers beside it. */
export function Gauge({ used, held = 0 }: GaugeProps) {
  return (
    <span className={styles.gauge} aria-hidden="true">
      <span className={styles.used} style={{ width: `${used}%` }} />
      {held > 0 && <span className={styles.held} style={{ width: `${Math.min(held, 100 - used)}%` }} />}
    </span>
  );
}

type Money = Pick<SpendSummary, "spent_usd" | "reserved_usd" | "limit_usd">;

/** "$5.84 of $12.00, and $0.92 held", with its bar when there is a limit. */
export function MoneyGauge({ spend }: { spend: Money }) {
  const { spent_usd: spent, reserved_usd: held, limit_usd: limit } = spend;
  return (
    <span className={styles.labelled}>
      {limit !== null && <Gauge used={percentOf(spent, limit)} held={percentOf(held, limit)} />}
      <span>
        {limit === null ? `${formatMoney(spent)} spent, no limit` : `${formatMoney(spent)} of ${formatMoney(limit)}`}
        {Number(held) > 0 && `, and ${formatMoney(held)} held`}
      </span>
    </span>
  );
}

/** "1 h 48 min of 3 h", with its bar when there is a limit. */
export function TimeGauge({ time }: { time: Pick<TimeSummary, "working_seconds" | "working_limit_seconds"> }) {
  const { working_seconds: worked, working_limit_seconds: limit } = time;
  return (
    <span className={styles.labelled}>
      {limit !== null && <Gauge used={percentOf(worked, limit)} />}
      <span>{limit === null ? `${duration(worked)} worked` : `${duration(worked)} of ${duration(limit)}`}</span>
    </span>
  );
}

/** Work held up by a decision. Say what is held up beside it. */
export function Hatching() {
  return <i className={styles.hatching} aria-hidden="true" />;
}
