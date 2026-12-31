import { useLayoutEffect, useState } from "react";
import type { Clause } from "@/api/contract";
import type { ClausePlace } from "@/lib/clauses";
import { rangesOf } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Sheet.module.css";

/** The lines that one passage answers. */
interface Placed {
  clauses: readonly Clause[];
  top: number;
}

const LINE = 26;

/**
 * The number of a line of the brief, in the sheet's own margin, beside the words that answer it.
 * Several lines that rest on one passage are one mark, "1–4", and each press goes on to the next.
 */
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
    sheet?.querySelector(`[data-answers~="${CSS.escape(selected)}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sheet, selected, isPlaced]);

  return placed.map(({ clauses, top }) => {
    const numbers = rangesOf(clauses.map(({ number }) => number));
    const at = clauses.findIndex(({ id }) => id === selected);
    const next = clauses[(at + 1) % clauses.length]!;
    return (
      <button
        key={`${numbers} ${top}`}
        type="button"
        className={styles.clauseNumber}
        style={{ top }}
        data-answers={clauses.map(({ id }) => id).join(" ")}
        aria-pressed={at !== -1}
        aria-label={`This answers ${clauses.length === 1 ? "line" : "lines"} ${numbers} of the brief`}
        title={clauses.map(({ number, text }) => `${number}. ${text}`).join("\n")}
        onClick={() => {
          go({ clause: next.id });
          open("brief");
        }}
      >
        {numbers}
      </button>
    );
  });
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
  const together = new Map<number, Clause[]>();
  for (const { place, top } of wanted) {
    const there = together.get(top) ?? [];
    if (!there.includes(place.clause)) together.set(top, [...there, place.clause]);
  }
  // Beside short passages one mark can reach down to the next, which then stands below it.
  let free = -Infinity;
  return [...together]
    .toSorted(([one], [other]) => one - other)
    .map(([wish, clauses]) => {
      const top = Math.max(wish, free);
      free = top + LINE;
      return { clauses: clauses.toSorted((one, other) => one.number - other.number), top };
    });
}
