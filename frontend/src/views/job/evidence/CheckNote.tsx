import type { Check, Proof as CheckProof } from "@/api/contract";
import { pageUrl } from "@/api/deliverables";
import { useModels } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { PatchFor } from "@/components/Patches";
import { When } from "@/components/When";
import { judgeWords } from "@/lib/judges";
import { useProof } from "../proof";
import styles from "./Evidence.module.css";
import { ProofTable } from "./ProofTable";

/** What a check found, beside the work it is about. */
export function CheckNote({ check }: { check: Check }) {
  const { job, search, go } = useProof();
  const models = useModels().data;
  const about = job.deliverables.find((deliverable) => deliverable.id === check.deliverable_id);
  const outdated = about && check.version !== null && check.version < about.current_version;
  return (
    <>
      <h3 className={styles.checkHead} data-status={check.status}>
        <PatchFor status={check.status} />
        <span>{check.name}</span>
        {search.check === check.id && <TextButton onClick={() => go({ check: undefined })}>Close</TextButton>}
      </h3>
      <div className={styles.checkBody}>
        {check.summary && <p>{check.summary}</p>}
        {check.proofs.map((proof) => (
          <ProofView key={`${proof.label} ${proof.page}`} proof={proof} />
        ))}
        <p className="quiet">
          {check.reviewer ? judgeWords(check, models) : check.method === "person" ? "Looked at by a person" : "Run by code"}
          {check.ran_at && (
            <>
              {" "}
              <When at={check.ran_at} as="afterVerb" />
            </>
          )}
          {about && check.version !== null && `, on version ${check.version} of ${about.title}`}.
        </p>
        {outdated && <p>{`${about.title} has changed since.`}</p>}
      </div>
    </>
  );
}

function ProofView({ proof }: { proof: CheckProof }) {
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
          <blockquote className={styles.said}>{proof.content.replaceAll(/\[\^c(\d+)\]/g, " (claim $1)")}</blockquote>
        </figure>
      );
  }
}
