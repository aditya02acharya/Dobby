import { useState } from "react";
import type { Deliverable, DeliverableContent } from "@/api/contract";
import { useSaveVersion } from "@/api/deliverables";
import { ApiError } from "@/api/http";
import { Button } from "@/components/Button";
import { Tick } from "@/components/Field";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { WritingArea } from "@/components/WritingArea";
import { useDraft } from "@/lib/useDraft";
import { useProof } from "../proof";
import styles from "./Sheet.module.css";

export interface EditSheetProps {
  deliverable: Deliverable;
  content: DeliverableContent;
  onClose: () => void;
}

/** The person's own hand on the text. What they change is kept as they wrote it. */
export function EditSheet({ deliverable, content, onClose }: EditSheetProps) {
  const { job, ended, go } = useProof();
  const stored = content.text ?? "";
  const [text, setText, clear] = useDraft(`edit ${deliverable.id} ${content.version}`, stored);
  const [lock, setLock] = useState(true);
  const save = useSaveVersion(job.id, deliverable.id);
  const changed = text !== stored;
  const newer = deliverable.current_version > content.version;

  const submit = () =>
    save.mutate(
      { text, base_version: content.version, note: "", lock_changes: lock },
      {
        onSuccess: () => {
          clear();
          go({ version: undefined });
          onClose();
        },
      },
    );

  return (
    <form
      className={styles.editing}
      onSubmit={(event) => {
        event.preventDefault();
        if (changed && !save.isPending) submit();
      }}
    >
      <Sheet className={styles.paper}>
        <WritingArea
          aria-label={`Text of ${deliverable.title}`}
          aria-describedby="how-to-edit"
          value={text}
          spellCheck
          readOnly={save.isPending}
          onChange={(event) => setText(event.target.value)}
        />
      </Sheet>
      <div className={styles.saving}>
        <p id="how-to-edit" className="quiet small">
          A number such as [^c4] belongs to the words before it and leads to their evidence. Leave it with them.
        </p>
        <Tick
          label="Keep what I change exactly as I write it"
          hint={ended ? "Also in a revision." : "Dobby writes round it from now on."}
          checked={lock}
          onChange={(event) => setLock(event.target.checked)}
        />
        {newer && <p>{`Dobby has saved version ${deliverable.current_version} meanwhile. Your changes are added to it.`}</p>}
        {save.error && (
          <>
            <Problem error={save.error} />
            {save.error instanceof ApiError && save.error.code === "conflict" && <p>What you wrote is still here.</p>}
          </>
        )}
        <div className={styles.buttons}>
          <Button type="submit" look="ink" busy={save.isPending} disabled={!changed}>
            Save as a new version
          </Button>
          <Button
            onClick={() => {
              clear();
              onClose();
            }}
          >
            {changed ? "Throw my changes away" : "Stop editing"}
          </Button>
        </div>
      </div>
    </form>
  );
}
