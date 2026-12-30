import type { FormEvent } from "react";
import { useState } from "react";
import { useSaveMemory } from "@/api/learning";
import type { Memory, MemoryKind } from "@/api/contract";
import { Button } from "@/components/Button";
import { TextArea, TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import styles from "../Learning.module.css";
import { endOfDay, lastDay } from "./until";

const WORDS: Record<MemoryKind, { label: string; example: string }> = {
  preference: { label: "What you prefer", example: "Such as: write dates as 4 January 2027." },
  personal: { label: "What it should know about you", example: "Such as: I am head of the purchasing team." },
  method: { label: "The lesson", example: "One piece of advice that would help in another job too. Everybody’s jobs get it, so name nobody." },
};

export interface MemoryFormProps {
  kind: MemoryKind;
  /** Leave it out to add one. */
  memory?: Memory;
  onDone: () => void;
}

export function MemoryForm({ kind, memory, onDone }: MemoryFormProps) {
  const save = useSaveMemory();
  const [text, setText] = useState(memory?.text ?? "");
  const [appliesTo, setAppliesTo] = useState(memory?.applies_to ?? "");
  const [until, setUntil] = useState(lastDay(memory?.expires_at ?? null));
  const { label, example } = WORDS[kind];

  const submit = (event: FormEvent) => {
    event.preventDefault();
    save.mutate(
      {
        ...(memory && { id: memory.id }),
        memory: { kind, text: text.trim(), applies_to: appliesTo.trim(), expires_at: endOfDay(until) },
      },
      { onSuccess: onDone },
    );
  };
  return (
    <form className={styles.form} onSubmit={submit}>
      <TextArea label={label} hint={example} required value={text} onChange={(event) => setText(event.target.value)} />
      <TextField
        label="When it is used"
        hint="Kinds of work, or words that a request would have, with commas between them. Leave it empty for every job."
        placeholder="slides, board paper"
        value={appliesTo}
        onChange={(event) => setAppliesTo(event.target.value)}
      />
      <TextField
        label="Last day"
        hint="Leave it empty if it holds until you say otherwise."
        type="date"
        value={until}
        onChange={(event) => setUntil(event.target.value)}
      />
      {memory?.trial && text.trim() !== memory.text && (
        <p>{memory.trial.status === "running" ? "Other words end the trial that is going on." : "The trial was of the old words, so it will no longer be shown."}</p>
      )}
      {save.error && <Problem error={save.error} />}
      <Button type="submit" look="ink" busy={save.isPending}>
        {memory ? "Save it" : "Add it"}
      </Button>
    </form>
  );
}
