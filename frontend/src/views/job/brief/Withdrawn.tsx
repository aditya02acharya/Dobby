import { useEditClause } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

/** Lines that no longer count. They keep their number, so nothing else is renumbered. */
export function Withdrawn() {
  const { job, mayAct, ended } = useProof();
  const edit = useEditClause(job.id);
  const withdrawn = job.brief.clauses.filter((clause) => !clause.active);
  if (withdrawn.length === 0) return null;
  return (
    <details className={`${styles.part} ${styles.more}`}>
      <summary>{`${count(withdrawn.length, "line")} withdrawn`}</summary>
      <ul className={styles.withdrawn}>
        {withdrawn.map((clause) => (
          <li key={clause.id}>
            <del>{`${clause.number}. ${clause.text}`}</del>{" "}
            {mayAct && !ended && (
              <TextButton onClick={() => edit.mutate({ clauseId: clause.id, edit: { active: true } })}>Put it back</TextButton>
            )}
          </li>
        ))}
      </ul>
      {edit.error && <Problem error={edit.error} />}
    </details>
  );
}
