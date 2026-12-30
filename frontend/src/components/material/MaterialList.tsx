import { useState } from "react";
import { TextButton } from "@/components/Button";
import { Tick } from "@/components/Field";
import { sizeWords } from "@/lib/size";
import { usesFor } from "@/lib/uses";
import { list } from "@/lib/words";
import { EditPasted } from "./EditPasted";
import type { Handing, Item } from "./handing";
import { asHanded, letterOf, purposeOf } from "./handing";
import styles from "./Material.module.css";
import { Opened } from "./Opened";
import { troublesOf } from "./trouble";
import { Troubles } from "./Troubles";
import { UseBlank } from "./UseBlank";

/** Pasted text up to this length can go back among the words. A longer one is refused as an instruction. */
const MOST_WORDS = 20_000;
/** So many rows are shown before somebody asks for the rest. */
const FEW = 8;

export interface MaterialListProps {
  items: readonly Item[];
  hand: Handing;
  /** What the person wrote so far. It says what most things are for. */
  words: string;
  /** Only on a new job, where nothing else has a letter yet. */
  lettered?: boolean;
  /** What was pasted last. What can still be done about it stands on its row. */
  fresh: number | null;
  onPutBack: (item: Item) => void;
  /** Only where there are lines to put them on. */
  onUseAsLines?: (item: Item) => void;
}

/** What goes along with the words: one row each, and a second line only for what somebody has to know. */
export function MaterialList({ items, words, ...row }: MaterialListProps) {
  const [all, setAll] = useState(false);
  if (items.length === 0) return null;
  const hidden = all || items.length <= FEW ? [] : items.slice(FEW);
  const unread = hidden.filter((item) => item.problem !== null || (item.file && troublesOf(item.file).length > 0));
  return (
    <div>
      <ul className={styles.items} aria-label="Material">
        {items.slice(0, items.length - hidden.length).map((item) => (
          <Row key={item.key} item={item} beside={items} words={words} {...row} />
        ))}
      </ul>
      {hidden.length > 0 && (
        <p className={styles.rest}>
          <TextButton onClick={() => setAll(true)}>{`Show all ${items.length}`}</TextButton>
          {unread.length > 0 && <span className="small"> Look at <strong>{list(unread.map(({ name }) => name))}</strong>.</span>}
        </p>
      )}
    </div>
  );
}

/** Things of one kind may have the same uses. */
const kindOf = (item: Item) => usesFor(asHanded(item)).suits.join();

const MAY_ASK = new Set<Item["what"]>(["message", "text"]);
const SHOWS_TROUBLE = new Set<Item["what"]>(["trace", "log"]);

function Row({ item, beside, words, hand, lettered, fresh, onPutBack, onUseAsLines }: Omit<MaterialListProps, "items"> & { item: Item; beside: readonly Item[] }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const { key, name, file, size, sent, problem, what, group } = item;
  const { use, origin } = purposeOf(item, words, beside.length === 1);
  // A deck and the tables dropped with it are not for the same.
  const together = group ? beside.filter((each) => each.group === group && kindOf(each) === kindOf(item)) : [];
  const called = lettered ? `${letterOf(key)}, ${name}` : name;
  // Once it is open, all of this stands under what is in it.
  const isFresh = fresh === key && !open;
  const secrets = file?.receipt.secrets ?? [];
  // What the person allowed is no trouble any more.
  const troubles = file ? troublesOf(item.showSecrets ? { ...file, receipt: { ...file.receipt, secrets: [] } } : file) : [];
  // A trace alone shows what broke. Nothing can be repaired from it.
  const lacksCode = what !== undefined && SHOWS_TROUBLE.has(what) && /\b(?:fix|repair)/i.test(words) && !beside.some((each) => purposeOf(each, words, false).use === "change");

  const putBack = item.at && size <= MOST_WORDS && <TextButton onClick={() => onPutBack(item)}>Put it back as text</TextButton>;
  const remove = (className = "") => (
    <TextButton className={className} aria-label={`Remove ${called}`} onClick={() => hand.remove(key)}>
      Remove
    </TextButton>
  );
  const asLines = onUseAsLines && what && MAY_ASK.has(what) && size <= MOST_WORDS && (
    <TextButton onClick={() => onUseAsLines(item)}>Use these as the lines of the brief</TextButton>
  );
  const second = (
    <>
      {problem && <strong role="alert">{problem} </strong>}
      {problem && hand.canRetry(key) && <TextButton onClick={() => hand.retry(key)}>Try again</TextButton>}
      {!file && !problem && <span role="status">{sent > 0 && size > 1_000_000 ? `Being sent, ${sizeWords(sent)} of ${sizeWords(size)}` : "Being sent and read"}</span>}
      <Troubles of={troubles} />
      {item.leftOut && item.leftOut.length > 0 && <span>{`Without ${list(item.leftOut)}. `}</span>}
      {item.replaces && <span>{`Instead of ${item.replaces}. `}</span>}
      {lacksCode && <span>This shows what broke. To have it repaired, add the program too. </span>}
      {isFresh && file && <span>{`${file.receipt.what ? `${file.receipt.what}, kept` : "Kept"} exactly as pasted. `}</span>}
      {isFresh && putBack} {isFresh && asLines}
    </>
  );
  const speaks = !file || troubles.length > 0 || Boolean(item.leftOut?.length) || item.replaces !== null || lacksCode || isFresh;

  return (
    <li className={styles.item} data-lettered={lettered || undefined}>
      {lettered && (
        <span className={styles.letter} aria-hidden="true">
          {letterOf(key)}
        </span>
      )}
      {file ? (
        <TextButton className={styles.name} aria-expanded={open} aria-label={called} onClick={() => setOpen(!open)}>
          {name}
        </TextButton>
      ) : (
        <span className={styles.name}>{name}</span>
      )}
      <span className={styles.use}>
        <UseBlank
          name={called}
          handed={asHanded(item)}
          use={use}
          origin={origin}
          together={together.length}
          onChoose={(next, forAll) => hand.change(forAll ? together.map((each) => each.key) : [key], { use: next, quotable: null })}
        />
      </span>
      {remove(file ? `${styles.remove} wide-only` : styles.remove)}
      {speaks && <div className={styles.second}>{second}</div>}
      {open && file && (
        <Opened file={file} use={use}>
          {what && <TextButton onClick={() => setEditing(true)}>Read, edit or rename it</TextButton>}
          {!isFresh && putBack}
          {!isFresh && asLines}
          {use === "look" && (
            <Tick label="Its facts may be used too" checked={item.quotable ?? false} onChange={(event) => hand.change([key], { quotable: event.target.checked })} />
          )}
          {secrets.length > 0 && (
            <Tick label="Show these values to the models" checked={item.showSecrets} onChange={(event) => hand.change([key], { showSecrets: event.target.checked })} />
          )}
          {remove("phone-only")}
        </Opened>
      )}
      {editing && <EditPasted item={item} hand={hand} onClose={() => setEditing(false)} />}
    </li>
  );
}
