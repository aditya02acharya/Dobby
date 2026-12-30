import { useEffect, useRef } from "react";
import type { Deliverable, DeliverableVersion } from "@/api/contract";
import { pageUrl } from "@/api/deliverables";
import { useLook } from "@/api/files";
import { Loaded } from "@/components/Loaded";
import { LookView } from "@/components/material/LookView";
import { Sheet } from "@/components/Sheet";
import { useProof } from "../proof";
import styles from "./Pages.module.css";

export interface PagesSheetProps {
  deliverable: Deliverable;
  version: DeliverableVersion;
}

/** Pictures of the finished pages, exactly as they would print. */
export function PagesSheet({ deliverable, version }: PagesSheetProps) {
  const { job, search } = useProof();
  const list = useRef<HTMLOListElement>(null);
  const isDeck = deliverable.kind === "slides";
  const word = isDeck ? "Slide" : "Page";
  const model = job.materials.find((each) => each.letter === deliverable.look);

  useEffect(() => {
    if (search.page !== undefined) list.current?.children[search.page - 1]?.scrollIntoView({ block: "start" });
  }, [search.page]);

  return (
    <>
      {model && (
        <details className={styles.look}>
          <summary>{`Compare with the look of ${model.letter}, ${model.name}`}</summary>
          <LookOf file={model.id} />
        </details>
      )}
      <ol ref={list} className={styles.pages} data-kind={isDeck ? "slides" : "pages"}>
        {Array.from({ length: version.page_count }, (_, index) => (
          // oxlint-disable-next-line react/no-array-index-key -- a page is its number
          <li key={index}>
            <Sheet>
              <img src={pageUrl(job.id, deliverable.id, version.number, index + 1)} alt={`${word} ${index + 1} of ${deliverable.title}`} loading="lazy" />
            </Sheet>
            <p>{`${word} ${index + 1} of ${version.page_count}`}</p>
          </li>
        ))}
      </ol>
    </>
  );
}

function LookOf({ file }: { file: string }) {
  const look = useLook(file);
  return (
    <div>
      <Loaded query={look} reading="Reading its look">
        {(found) => <LookView look={found} />}
      </Loaded>
    </div>
  );
}
