import { useState } from "react";
import { useEditClause } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Problem, Said } from "@/components/Said";
import { useProof } from "../proof";
import styles from "./Brief.module.css";
import { EditLine } from "./ClauseItem";

export function AddLine() {
  const { job } = useProof();
  const [writing, setWriting] = useState(false);
  const add = useEditClause(job.id);
  return (
    <div className={styles.add}>
      {writing ? (
        <EditLine
          text=""
          label="Another thing it must do"
          save="Add this line"
          busy={add.isPending}
          onSave={(text) => add.mutate({ edit: { text } }, { onSuccess: () => setWriting(false) })}
          onCancel={() => setWriting(false)}
        />
      ) : (
        <TextButton onClick={() => setWriting(true)}>Add a line</TextButton>
      )}
      {add.error && <Problem error={add.error} />}
      {add.isSuccess && !writing && <Said>Added. Dobby plans a check for it.</Said>}
    </div>
  );
}
