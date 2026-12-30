import { useEffect, useState } from "react";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { TextArea, TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import type { Handing, Item } from "./handing";
import styles from "./Material.module.css";

/** All of a pasted text, to read, correct or rename before it is sent. */
export function EditPasted({ item, hand, onClose }: { item: Item; hand: Handing; onClose: () => void }) {
  const [name, setName] = useState(item.name);
  const [text, setText] = useState<string | null>(null);
  const [original, setOriginal] = useState("");
  const [problem, setProblem] = useState<Error | null>(null);
  useEffect(() => {
    let open = true;
    hand.textOf(item).then(
      (words) => {
        if (!open) return;
        setText(words);
        setOriginal(words);
      },
      (cause: Error) => open && setProblem(cause),
    );
    return () => void (open = false);
  }, [hand, item]);
  const changed = text !== null && text.trim() !== "" && name.trim() !== "" && (text !== original || name.trim() !== item.name);
  return (
    <Dialog open wide title={item.name} onClose={onClose}>
      <form
        className={styles.editing}
        onSubmit={(event) => {
          event.preventDefault();
          event.stopPropagation(); // the sheet behind it is a form too
          if (!changed) return;
          // A text area has only one kind of line end, so the other one is put back.
          hand.rewrite(item.key, name.trim(), original.includes("\r\n") ? text.replace(/\r?\n/g, "\r\n") : text);
          onClose();
        }}
      >
        <TextField label="Name" value={name} onChange={(event) => setName(event.target.value)} />
        {problem && <Problem error={problem} />}
        {text !== null && <TextArea label="Text" spellCheck={false} wrap="off" value={text} onChange={(event) => setText(event.target.value)} />}
        <Button type="submit" look="ink" disabled={!changed}>
          Save
        </Button>
      </form>
    </Dialog>
  );
}
