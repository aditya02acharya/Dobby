import styles from "./Scale.module.css";

/** Where a value lies between the least and the most of its column. The words above it say the same. */
export function Scale({ at, judged }: { at: readonly number[]; judged: boolean }) {
  const [from] = at;
  if (from === undefined) return null;
  const to = at.at(-1) ?? from;
  return (
    <span className={styles.scale} aria-hidden="true">
      <i data-judged={judged || undefined} style={{ insetInlineStart: `${from * 100}%`, width: `calc(${(to - from) * 100}% + 10px)` }} />
    </span>
  );
}

/** The person's limit, through the whole height of a cell. */
export function LimitLine({ at }: { at: number }) {
  return <span className={styles.limit} aria-hidden="true" style={{ insetInlineStart: `calc((100% - var(--end) - 10px) * ${at} + 4px)` }} />;
}
