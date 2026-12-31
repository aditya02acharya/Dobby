import { useEffect, useRef } from "react";
import type { Deliverable, DeliverableVersion } from "@/api/contract";
import { pageUrl } from "@/api/deliverables";
import { useLook } from "@/api/files";
import { Loaded } from "@/components/Loaded";
import { LookView } from "@/components/material/LookView";
import { Note } from "@/components/ManuscriptSpots";
import { Sheet } from "@/components/Sheet";
import { useDeciding } from "../digest/deciding";
import { placesIn } from "../digest/spots";
import { useProof } from "../proof";
import styles from "./Pages.module.css";

export interface PagesSheetProps {
  deliverable: Deliverable;
  version: DeliverableVersion;
}

/** Pictures of the finished pages, exactly as they would print. */
export function PagesSheet({ deliverable, version }: PagesSheetProps) {
  const { job, search } = useProof();
  const { digest, looks } = useDeciding();
  const spots = placesIn(digest, { deliverable_id: deliverable.id, version: version.number });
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
        {Array.from({ length: version.page_count }, (_, index) => {
          const here = spots.filter(({ spot }) => spot.kind === "page" && spot.start === index + 1);
          return (
          // oxlint-disable-next-line react/no-array-index-key -- a page is its number
          <li key={index} data-spot={here.map(({ key }) => key).join(" ") || undefined} data-lit={here.some(({ key }) => looks.get(key)?.lit) || undefined}>
            <Sheet>
              <img src={pageUrl(job.id, deliverable.id, version.number, index + 1)} alt={`${word} ${index + 1} of ${deliverable.title}`} loading="lazy" />
            </Sheet>
            <p>{`${word} ${index + 1} of ${version.page_count}`}</p>
            {here.map(({ key }) => {
              const look = looks.get(key);
              return look?.note && <Note key={key} look={look} />;
            })}
          </li>
          );
        })}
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
