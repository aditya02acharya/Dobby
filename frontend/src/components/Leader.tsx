import styles from "./Leader.module.css";

export interface Point {
  x: number;
  y: number;
}

export interface LeaderProps {
  /** On the edge of the sheet, level with the end of the passage. Never between lines of text. */
  from: Point;
  /** The top left corner of the note. */
  to: Point;
  /** What the line belongs to. It is drawn afresh when this changes, and otherwise only moves. */
  name: string;
  /** `ink` for the person's own wording, `failed` for the proof of a failed check. */
  tone?: "evidence" | "ink" | "failed";
}

/**
 * The line from the current passage to its note. Draw only the current one, inside an `<svg>` that
 * covers the space between the sheet and the margin.
 */
export function Leader({ from, to, name, tone = "evidence" }: LeaderProps) {
  const turn = from.x + (to.x - from.x) * 0.6;
  return (
    <path
      key={name}
      className={styles.leader}
      data-tone={tone}
      pathLength={1}
      d={`M${from.x} ${from.y}H${from.x + 8}L${turn} ${to.y}H${to.x}`}
    />
  );
}
