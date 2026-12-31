import { useState } from "react";
import type { Deliverable, DeliverableVersion } from "@/api/contract";
import { downloadUrl } from "@/api/deliverables";
import { Note } from "@/components/ManuscriptSpots";
import { Sheet } from "@/components/Sheet";
import { useDeciding } from "../digest/deciding";
import { placesIn } from "../digest/spots";
import { useProof } from "../proof";
import { NoPreview } from "./NoPreview";
import styles from "./Pages.module.css";

/** A picture as a picture, the file itself. One that is drawn in words runs nothing and loads nothing here, because it is an image to the browser. */
export function PictureSheet({ deliverable, version }: { deliverable: Deliverable; version: DeliverableVersion }) {
  const { job } = useProof();
  const { digest, looks } = useDeciding();
  const [isBroken, setIsBroken] = useState(false);
  const here = placesIn(digest, { deliverable_id: deliverable.id, version: version.number }).filter(({ spot }) => spot.kind === "page" || spot.kind === "file");
  if (isBroken) return <NoPreview filename={deliverable.filename} />;
  return (
    <div className={styles.picture} data-spot={here.map(({ key }) => key).join(" ") || undefined}>
      <Sheet>
        <img src={downloadUrl(job.id, deliverable.id, version.number)} alt={deliverable.title} data-drawn={deliverable.media_type === "image/svg+xml" || undefined} onError={() => setIsBroken(true)} />
      </Sheet>
      {here.map(({ key }) => {
        const look = looks.get(key);
        return look?.note && <Note key={key} look={look} />;
      })}
    </div>
  );
}
