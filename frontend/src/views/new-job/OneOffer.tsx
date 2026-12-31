import { Button, TextButton } from "@/components/Button";
import type { Handing, Item } from "@/components/material/handing";
import { asHanded, letterOf } from "@/components/material/handing";
import type { Line } from "@/lib/brief";
import { requestOf } from "@/lib/brief";
import { offerFor } from "@/lib/offers";
import styles from "./JobSheet.module.css";

export interface OneOfferProps {
  items: readonly Item[];
  lines: readonly Line[];
  keptAsText: boolean;
  hand: Handing;
  onLinesTaken: () => void;
}

const NAMES: Record<string, string> = { code: "code", diff: "changes to code", trace: "an error message", log: "a log", table: "a table", json: "data" };

/** Something the words leave open. The job can start without an answer, and it says what happens then. */
export function OneOffer({ items, lines, keptAsText, hand, onLinesTaken }: OneOfferProps) {
  const open = items.filter(({ use }) => use === null).map((item) => Object.assign(asHanded(item), { item }));
  const offer = offerFor(open, items.map(asHanded), lines, keptAsText);
  if (!offer) return null;
  if (offer.kind === "lines") {
    const take = () => {
      hand.paste({ what: offer.what, words: [], file: requestOf(lines) }, { line: 0, at: 0 });
      onLinesTaken();
    };
    return (
      <p>
        {`This looks like ${NAMES[offer.what] ?? "pasted text"} that was pasted. `}
        <TextButton onClick={take}>Make it a file</TextButton>
      </p>
    );
  }
  const { key, name } = offer.item.item;
  const what = /\.do/i.test(name) ? "document" : "deck";
  return (
    <section className={styles.offer} aria-label={`What ${letterOf(key)} is for`}>
      <p>{`Change ${letterOf(key)}, or make a new ${what} that looks like it?`}</p>
      <p className={styles.answers}>
        <Button onClick={() => hand.change([key], { use: "change" })}>{`Change ${letterOf(key)}`}</Button>
        <Button onClick={() => hand.change([key], { use: "look" })}>Make a new one</Button>
      </p>
      <p className="pencil small">{`If you start now, Dobby makes a new ${what} that looks like it.`}</p>
    </section>
  );
}
