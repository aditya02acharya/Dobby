import type { Check, Proof } from "@/api/contract";
import { pageUrl } from "@/api/deliverables";
import { useProof } from "../proof";
import { ProofTable } from "./ProofTable";
import styles from "./Why.module.css";

/** What a check left behind to be looked at. */
export function Proofs({ check }: { check: Check }) {
  return (
    <div className={styles.proofs}>
      {check.proofs.map((proof) => (
        <ProofView key={`${proof.label} ${proof.page}`} proof={proof} />
      ))}
    </div>
  );
}

function ProofView({ proof }: { proof: Proof }) {
  const { job, go } = useProof();
  switch (proof.kind) {
    case "table":
      return (
        <figure>
          <figcaption>{proof.label}</figcaption>
          <ProofTable markdown={proof.content} />
        </figure>
      );
    case "page":
      if (!proof.deliverable_id || proof.version === null || proof.page === null) return <p>{proof.label}</p>;
      return (
        <figure>
          <button
            type="button"
            className={styles.pageProof}
            onClick={() => go({ deliverable: proof.deliverable_id!, version: proof.version!, page: proof.page!, view: "pages" })}
          >
            <img src={pageUrl(job.id, proof.deliverable_id, proof.version, proof.page)} alt={`${proof.label}, as it looks`} loading="lazy" />
          </button>
          <figcaption>{proof.label}</figcaption>
        </figure>
      );
    case "link":
      return /^https?:/i.test(proof.content) ? (
        <p>
          <a href={proof.content} target="_blank" rel="noopener noreferrer">
            {proof.label}
          </a>
        </p>
      ) : (
        <p>{proof.label}</p>
      );
    case "log":
      return (
        <figure>
          <figcaption>{proof.label}</figcaption>
          <pre className={styles.log}>{proof.content}</pre>
        </figure>
      );
    default:
      return (
        <figure>
          <figcaption>{proof.label}</figcaption>
          <blockquote className={styles.said}>{proof.content.replaceAll(/\[\^c(\d+)\]/g, " (statement $1)")}</blockquote>
        </figure>
      );
  }
}
