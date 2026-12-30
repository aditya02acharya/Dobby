import { useState } from "react";
import type { Deliverable } from "@/api/contract";
import { siteUrl, useHasSite } from "@/api/deliverables";
import { TextButton } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { useProof } from "../proof";
import { NoPreview } from "./NoPreview";
import styles from "./Pages.module.css";

export interface SiteSheetProps {
  deliverable: Deliverable;
  version: number;
  onSheet: (sheet: HTMLElement | null) => void;
}

/** A website, running. The frame has no access to Dobby, to the network or to this page. */
export function SiteSheet({ deliverable, version, onSheet }: SiteSheetProps) {
  const { job } = useProof();
  const [narrow, setNarrow] = useState(false);
  const hasSite = useHasSite(job.id, deliverable.id, version);
  if (hasSite.data === false || hasSite.error) return <NoPreview filename={deliverable.filename} />;
  return (
    <div className={styles.site}>
      <p className={`${styles.widths} wide-only`}>
        <TextButton aria-pressed={!narrow} onClick={() => setNarrow(false)}>
          Full width
        </TextButton>
        <TextButton aria-pressed={narrow} onClick={() => setNarrow(true)}>
          As on a phone
        </TextButton>
      </p>
      <Sheet ref={onSheet} className={styles.frame} data-narrow={narrow || undefined}>
        <iframe title={`${deliverable.title}, running`} src={siteUrl(job.id, deliverable.id, version, "")} sandbox="allow-scripts" />
      </Sheet>
      <p className="quiet small">It runs here cut off from the network and from your data, so links to other sites do not open.</p>
    </div>
  );
}
