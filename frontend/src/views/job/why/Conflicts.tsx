import type { Claim, Conflict } from "@/api/contract";
import { useProof } from "../proof";
import styles from "./Why.module.css";

/** Where the sources behind one statement disagree, or did until it was settled. */
export function Disagreement({ claim }: { claim: Claim }) {
  const { job } = useProof();
  return job.conflicts
    .filter((conflict) => conflict.claim_ids.includes(claim.id))
    .map((conflict) => (
      <details key={conflict.id} className={styles.disagree} open={!conflict.resolved}>
        <summary>{conflict.resolved ? "Sources disagreed on this" : "Sources disagree on this"}</summary>
        <ConflictTable conflict={conflict} />
      </details>
    ));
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
      {conflict.resolved && <p className="quiet">{conflict.resolution}</p>}
    </>
  );
}
