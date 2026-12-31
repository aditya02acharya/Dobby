import { useLayoutEffect, useState } from "react";
import type { ClausePlace } from "@/lib/clauses";
import { useProof } from "../proof";
import styles from "./Sheet.module.css";

interface Placed {
  place: ClausePlace;
  top: number;
}

const LINE = 26;

/** The number of a line of the brief, in the sheet's own margin, beside the words that answer it. */
export function ClauseNumbers({ sheet, places }: { sheet: HTMLElement | null; places: readonly ClausePlace[] }) {
  const { search, go, open } = useProof();
  const [placed, setPlaced] = useState<readonly Placed[]>([]);

  useLayoutEffect(() => {
    if (!sheet) return undefined;
    const measure = () => setPlaced(measured(sheet, places));
    const observer = new ResizeObserver(measure);
    observer.observe(sheet);
    return () => observer.disconnect();
  }, [sheet, places]);

  const selected = search.clause;
  const isPlaced = placed.length > 0;
  useLayoutEffect(() => {
    if (selected === undefined || !isPlaced) return;
    sheet?.querySelector(`[data-answers="${CSS.escape(selected)}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sheet, selected, isPlaced]);

  return placed.map(({ place: { clause, from }, top }) => (
    <button
      key={`${clause.id} ${from}`}
      type="button"
      className={styles.clauseNumber}
      style={{ top }}
      data-answers={clause.id}
      aria-pressed={clause.id === selected}
      aria-label={`This answers line ${clause.number} of the brief`}
      title={clause.text}
      onClick={() => {
        go({ clause: clause.id });
        open("brief");
      }}
    >
      {clause.number}
    </button>
  ));
}

function measured(sheet: HTMLElement, places: readonly ClausePlace[]): Placed[] {
  const origin = sheet.getBoundingClientRect().top;
  const blocks = [...sheet.querySelectorAll<HTMLElement>("[data-from]")].map((element) => ({
    from: Number(element.dataset["from"]),
    to: Number(element.dataset["to"]),
    element,
  }));
  const wanted = places.flatMap((place) => {
    // The last one that holds it is the innermost: an item, not its list.
    const block = blocks.findLast(({ from, to }) => from <= place.from && place.from < to);
    return block ? [{ place, top: Math.round(block.element.getBoundingClientRect().top - origin) }] : [];
  });
  // Several beside one short passage reach down to the next, whose own number then stands below them.
  let free = -Infinity;
  return wanted
    .toSorted((one, other) => one.top - other.top)
    .map(({ place, top }) => {
      const at = Math.max(top, free);
      free = at + LINE;
      return { place, top: at };
    });
}
