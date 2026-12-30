import { useState } from "react";
import type { Memory } from "@/api/contract";
import { useMemory } from "@/api/learning";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Problem } from "@/components/Said";
import { useNow } from "@/lib/useNow";
import styles from "../Learning.module.css";
import { useRights } from "../rights";
import { MemoryForm } from "./MemoryForm";
import { useDecide, Verbs } from "./Verbs";
import { appliesWords, untilWords, usesWords } from "./words";

export function Preferences() {
  const memory = useMemory();
  return (
    <>
      <p className={styles.lead}>
        Dobby reads these before it starts a job of yours. Only you see them. They are advice, so none of them can change a limit, a permission or a check.
      </p>
      <Loaded query={memory} reading="Reading what Dobby remembers">
        {(all) => (
          <>
            <Kept
              kind="preference"
              title="How you like your work done"
              add="Add a preference"
              none="Nothing yet. When you have corrected the same thing twice, write it here."
              memories={all}
            />
            <Kept
              kind="personal"
              title="About you"
              note="Kept apart from the rest. Dobby makes no lessons of this, and nobody else’s jobs get it."
              add="Add something about you"
              none="Dobby knows only your name."
              memories={all}
            />
          </>
        )}
      </Loaded>
    </>
  );
}

interface KeptProps {
  kind: "preference" | "personal";
  title: string;
  note?: string;
  add: string;
  none: string;
  memories: readonly Memory[];
}

function Kept({ kind, title, note, add, none, memories }: KeptProps) {
  const { takesPart } = useRights();
  const [adding, setAdding] = useState(false);
  const those = memories.filter((each) => each.kind === kind);
  const inOrder = [...those.filter((each) => each.status !== "retired"), ...those.filter((each) => each.status === "retired")];
  return (
    <Section title={title} className={styles.kept} aside={takesPart && <Button size="lesser" onClick={() => setAdding(true)}>{add}</Button>}>
      {note && <p className={`quiet ${styles.note}`}>{note}</p>}
      {inOrder.length === 0 && <p className={styles.none}>{none}</p>}
      <ul className={styles.memories}>
        {inOrder.map((each) => (
          <Remembered key={each.id} memory={each} mayChange={takesPart} />
        ))}
      </ul>
      <Dialog open={adding} onClose={() => setAdding(false)} title={add}>
        <MemoryForm kind={kind} onDone={() => setAdding(false)} />
      </Dialog>
    </Section>
  );
}

function Remembered({ memory, mayChange }: { memory: Memory; mayChange: boolean }) {
  const now = useNow();
  const { decide, isPending, error } = useDecide(memory);
  const aside = memory.status === "retired";
  const change = aside ? "Use it again" : "Set it aside";
  return (
    <li data-aside={aside || undefined}>
      <div>
        <h3>{memory.text}</h3>
        <p className="quiet small">{[appliesWords(memory), untilWords(memory, now)].filter(Boolean).join(" ")}</p>
      </div>
      <p>{aside ? <strong>Set aside.</strong> : usesWords(memory)}</p>
      <div className={styles.acts}>
        {mayChange && (
          <Button size="lesser" busy={isPending} aria-label={`${change}: ${memory.text}`} onClick={() => decide(aside ? "active" : "retired")}>
            {change}
          </Button>
        )}
        <Verbs memory={memory} mayChange={mayChange} />
        {error && <Problem error={error} />}
      </div>
    </li>
  );
}
