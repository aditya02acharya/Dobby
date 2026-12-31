import { useLayoutEffect, useMemo, useState } from "react";
import type { ClausePlace } from "@/lib/clauses";
import { useProof } from "../proof";
import styles from "./Sheet.module.css";

/** The number of the chosen line of the brief, in the sheet's own margin, beside each passage that answers it. */
export function ClauseNumbers({ sheet, places }: { sheet: HTMLElement | null; places: readonly ClausePlace[] }) {
  const { search } = useProof();
  const chosen = useMemo(() => places.filter(({ clause }) => clause.id === search.clause), [places, search.clause]);
  const [tops, setTops] = useState<readonly number[]>([]);

  useLayoutEffect(() => {
    if (!sheet) return undefined;
    const measure = () => setTops(measured(sheet, chosen));
    const observer = new ResizeObserver(measure);
    observer.observe(sheet);
    return () => observer.disconnect();
  }, [sheet, chosen]);

  const isPlaced = tops.length > 0;
  useLayoutEffect(() => {
    if (isPlaced) sheet?.querySelector("[data-answers]")?.scrollIntoView({ block: "nearest" });
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- another line is another place
  }, [sheet, chosen, isPlaced]);

  const line = chosen[0]?.clause;
  if (!line) return null;
  return tops.map((top) => (
    <span key={top} className={styles.clauseNumber} style={{ top }} data-answers={line.id}>
      <span className="visually-hidden">This answers line </span>
      {line.number}
    </span>
  ));
}

/** How far down each passage stands. Two of them in one block are one mark. */
function measured(sheet: HTMLElement, places: readonly ClausePlace[]): number[] {
  const origin = sheet.getBoundingClientRect().top;
  const blocks = [...sheet.querySelectorAll<HTMLElement>("[data-from]")];
  const found = places.flatMap(({ from }) => {
    // The last one that holds it is the innermost: an item, not its list.
    const block = blocks.findLast(({ dataset }) => Number(dataset["from"]) <= from && from < Number(dataset["to"]));
    return block ? [Math.round(block.getBoundingClientRect().top - origin)] : [];
  });
  return [...new Set(found)].toSorted((one, other) => one - other);
}
