import { DeleteJob } from "./DeleteJob";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

/** Who else has to do with this job, and the way to be rid of it. */
export function ThisJob() {
  const { job, mayAct } = useProof();
  const { viewers, approvers } = job;
  return (
    <section aria-label="This job">
      <h3>This job</h3>
      <dl className={styles.split}>
        <div>
          <dt>Shared with</dt>
          <dd>{viewers.length > 0 ? viewers.join(", ") : "Nobody"}</dd>
        </div>
        {approvers.length > 0 && (
          <div>
            <dt>May also approve</dt>
            <dd>{approvers.join(", ")}</dd>
          </div>
        )}
      </dl>
      <p className="quiet">Owners see every job.</p>
      {mayAct && <DeleteJob />}
    </section>
  );
}
