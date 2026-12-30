import { Link } from "@tanstack/react-router";
import { useMemo } from "react";
import type { Claim, JobDetail, SheetPreview } from "@/api/contract";
import { pageUrl, useDeliverableContent } from "@/api/deliverables";
import { Manuscript } from "@/components/Manuscript";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { columnName, looksLikeNumber } from "@/lib/cells";
import styles from "./ReplayView.module.css";
import type { Standing } from "./story";

/** The file that was saved last by then, as it was then. */
export function WorkThen({ job, standing }: { job: JobDetail; standing: Standing }) {
  const [id, version] = [...standing.versions].at(-1) ?? ["", 0];
  const deliverable = job.deliverables.find((each) => each.id === id);
  const content = useDeliverableContent(job.id, deliverable?.id, version);
  const claims = useMemo(() => claimsThen(job.claims, standing), [job.claims, standing]);
  if (!deliverable) return <p className={`${styles.nothing} quiet`}>Nothing was written yet.</p>;
  const pages = deliverable.versions.find((each) => each.number === version)?.page_count ?? 0;
  const text = content.data?.text;
  const cells = content.data?.sheet[0];
  return (
    <section className={styles.work} aria-label="The work at this point">
      <p className={styles.which}>
        <span>{`${deliverable.title}, version ${version}`}</span>
        <Link to="/jobs/$id" params={{ id: job.id }} search={{ deliverable: deliverable.id, version }}>
          Open this version
        </Link>
      </p>
      {content.error && <Problem error={content.error} />}
      {text ? (
        <Sheet className={styles.paper}>
          <Manuscript text={text} marks={content.data?.marks} claims={claims} headingLevel={3} />
        </Sheet>
      ) : cells ? (
        // It may be wider than the page, and a keyboard has to be able to scroll it.
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        <Sheet className={styles.cells} tabIndex={0} role="region" aria-label={`Cells of ${deliverable.title}`}>
          <Cells sheet={cells} />
        </Sheet>
      ) : (
        content.data &&
        pages > 0 && (
          <Sheet>
            <img className={styles.page} src={pageUrl(job.id, deliverable.id, version, 1)} alt={`First page of ${deliverable.title}`} />
          </Sheet>
        )
      )}
    </section>
  );
}

function Cells({ sheet }: { sheet: SheetPreview }) {
  return (
    <table aria-label={sheet.name}>
      <tbody>
        {sheet.rows.map((row, index) => (
          // oxlint-disable-next-line react/no-array-index-key -- a row is its number
          <tr key={index}>
            <th scope="row">{index + 1}</th>
            {row.map((cell, column) => (
              <td key={columnName(column)} data-number={looksLikeNumber(cell) || undefined}>
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Verdicts that came later are taken back, so that an underline looks as it did then. */
function claimsThen(claims: readonly Claim[], { verdicts, claims: known }: Standing): Claim[] {
  return claims
    .filter((claim) => known.includes(claim.id))
    .map((claim) =>
      Object.assign({}, claim, {
        evidence: claim.evidence.map((passage) => Object.assign({}, passage, { support: verdicts.get(passage.id) ?? "not_judged" })),
      }),
    );
}
