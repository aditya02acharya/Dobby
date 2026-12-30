import { useState } from "react";
import type { Memory, MemoryStatus } from "@/api/contract";
import { useDeleteMemory, useSaveMemory } from "@/api/learning";
import { TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import styles from "../Learning.module.css";
import { MemoryForm } from "./MemoryForm";
import { Versions } from "./Versions";

/** Puts a memory in use or sets it aside, with its words as they are. */
export function useDecide(memory: Memory) {
  const save = useSaveMemory();
  const { id, kind, text, applies_to, expires_at } = memory;
  return { ...save, decide: (status: MemoryStatus) => save.mutate({ id, memory: { kind, text, applies_to, expires_at, status } }) };
}

/** What can be done with any memory, whatever it is about. */
export function Verbs({ memory, mayChange }: { memory: Memory; mayChange: boolean }) {
  const remove = useDeleteMemory();
  const [open, setOpen] = useState<"change" | "versions" | "forget" | null>(null);
  const close = () => setOpen(null);
  return (
    <div className={styles.verbs}>
      {mayChange && (
        <TextButton aria-label={`Change: ${memory.text}`} onClick={() => setOpen("change")}>
          Change
        </TextButton>
      )}
      <TextButton aria-label={`Earlier wording: ${memory.text}`} onClick={() => setOpen("versions")}>
        Earlier wording
      </TextButton>
      {mayChange && (
        <TextButton aria-label={`Forget: ${memory.text}`} onClick={() => setOpen("forget")}>
          Forget
        </TextButton>
      )}
      <Dialog open={open === "change"} onClose={close} title={memory.kind === "method" ? "Change the lesson" : "Change it"}>
        <MemoryForm kind={memory.kind} memory={memory} onDone={close} />
      </Dialog>
      <Dialog open={open === "versions"} onClose={close} title="Earlier wording">
        <Versions memory={memory} mayChange={mayChange} onDone={close} />
      </Dialog>
      <Confirm
        open={open === "forget"}
        onClose={close}
        title="Forget this?"
        action="Forget it"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(memory.id, { onSuccess: close })}
      >
        <p>“{memory.text}”</p>
        <p>Its earlier wording and the record of which jobs used it go too.</p>
      </Confirm>
    </div>
  );
}
