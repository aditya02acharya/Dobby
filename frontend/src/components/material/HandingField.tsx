import type { ClipboardEvent, ComponentProps, KeyboardEvent, ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { afterwards } from "@/api/afterwards";
import { TextArea } from "@/components/Field";
import { isUndo } from "@/lib/keyboard";
import { readPaste } from "@/lib/paste";
import { AddFiles } from "./AddFiles";
import type { Item } from "./handing";
import { useHanding } from "./handing";
import styles from "./Material.module.css";
import { MaterialList } from "./MaterialList";

export interface HandingFieldProps extends Omit<ComponentProps<"textarea">, "value" | "onChange"> {
  label: ReactNode;
  /** Names its list: "tell job_1". Read it with `itemsAt(place)` when the words are sent. */
  place: string;
  value: string;
  onChange: (words: string) => void;
  /** False where "Add files" would only be in the way until somebody writes. */
  offersFiles?: boolean;
}

/** A field for words, where a long text or code that is pasted becomes a file under it. */
export function HandingField({ label, place, value, onChange, offersFiles = true, onKeyDown, ...area }: HandingFieldProps) {
  const { items, hand } = useHanding(place);
  const [fresh, setFresh] = useState<readonly number[]>([]);
  /** The paste, as long as nothing was done after it. */
  const last = useRef<{ keys: readonly number[]; words: string } | null>(null);
  const latest = useRef(value);
  useEffect(() => {
    latest.current = value;
  });
  const write = (words: string) => {
    last.current = null;
    onChange(words);
  };

  const onPaste = (event: ClipboardEvent<HTMLTextAreaElement>) => {
    const text = event.clipboardData.getData("text/plain");
    const files = Array.from(event.clipboardData.files);
    if (text === "" && files.length > 0) {
      event.preventDefault();
      return hand.add(files);
    }
    const paste = readPaste(text);
    if (paste.file === "") return undefined; // the browser pastes it, with its line breaks
    event.preventDefault();
    const { selectionStart: from, selectionEnd: to } = event.currentTarget;
    const before = value;
    if (paste.words.length > 0) write(value.slice(0, from) + paste.words.join("\n") + value.slice(to));
    const keys = hand.paste(paste, { line: 0, at: from + paste.words.join("\n").length });
    last.current = { keys, words: before };
    setFresh(keys);
  };

  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (last.current && items.some(({ key }) => last.current?.keys.includes(key)) && isUndo(event)) {
      event.preventDefault();
      last.current.keys.forEach(hand.remove);
      write(last.current.words);
    }
    onKeyDown?.(event);
  };

  const putBack = (item: Item) =>
    afterwards(hand.textOf(item), (text) => {
      const words = latest.current;
      const at = Math.min(item.at?.at ?? words.length, words.length);
      write(words.slice(0, at) + text + words.slice(at));
      hand.remove(item.key);
    });

  return (
    <div className={styles.handing}>
      <TextArea {...area} label={label} value={value} onChange={(event) => write(event.target.value)} onPaste={onPaste} onKeyDown={onKey} />
      <MaterialList items={items} hand={hand} words={value} fresh={fresh} onPutBack={putBack} />
      {(offersFiles || items.length > 0) && (
        <p className="small">
          <AddFiles hand={hand} folders={false} />
        </p>
      )}
    </div>
  );
}
