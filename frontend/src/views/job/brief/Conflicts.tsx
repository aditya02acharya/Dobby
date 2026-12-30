import type { Conflict } from "@/api/contract";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

/** Where sources or files disagree, what each says, and which one was used. */
export function Conflicts() {
  const { job } = useProof();
  if (job.conflicts.length === 0) return null;
  const openFirst = job.conflicts.toSorted((a, b) => Number(a.resolved) - Number(b.resolved));
  return (
    <section className={styles.part} aria-label="Sources that disagree">
      <h3>Sources that disagree</h3>
      {openFirst.map((conflict) => (
        <div key={conflict.id} className={styles.conflict}>
          <p>{conflict.summary}</p>
          <ConflictTable conflict={conflict} />
        </div>
      ))}
    </section>
  );
}

export function ConflictTable({ conflict }: { conflict: Conflict }) {
  const { job } = useProof();
  const origin = (position: Conflict["positions"][number]) =>
    job.sources.find((source) => source.id === position.source_id)?.title ??
    job.deliverables.find((deliverable) => deliverable.id === position.deliverable_id)?.title ??
    "Not named";
  return (
    <>
      <table className={styles.positions}>
        <caption className="visually-hidden">{conflict.summary}</caption>
        <thead>
          <tr>
            <th scope="col">Who</th>
            <th scope="col">Says</th>
          </tr>
        </thead>
        <tbody>
          {conflict.positions.map((position) => (
            <tr key={`${position.source_id} ${position.deliverable_id} ${position.value}`}>
              <th scope="row">
                {origin(position)}
                {position.note && <span className="quiet">{position.note}</span>}
              </th>
              <td>{position.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {conflict.effect && <p>{conflict.effect}</p>}
      <p className={conflict.resolved ? "quiet" : styles.unsettled}>
        {conflict.resolved ? conflict.resolution : "Not settled yet."}
      </p>
    </>
  );
}
