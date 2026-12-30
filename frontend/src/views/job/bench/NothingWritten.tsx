import type { ReactNode } from "react";
import { useState } from "react";
import type { Deliverable } from "@/api/contract";
import { When } from "@/components/When";
import { sourceWords } from "../evidence/PassageView";
import { EvidenceRail } from "../evidence/EvidenceRail";
import { OutcomeOrNotice } from "../Outcome";
import { useProof } from "../proof";
import { LiveDraft } from "../sheet/ManuscriptSheet";
import { TextButton } from "@/components/Button";
import { useNow } from "@/lib/useNow";
import { Sheet } from "@/components/Sheet";
import { fileOfDraft, useLiveText } from "@/events/live";
import sheetStyles from "../sheet/Sheet.module.css";
import styles from "./Bench.module.css";

/** Before there is a file: what the job is doing and what it has read. There is no sheet, because there is no work yet. */
export function NothingWritten({ bar, deliverable }: { bar?: ReactNode; deliverable?: Deliverable }) {
  const { job, ended, go } = useProof();
  const [bench, setBench] = useState<HTMLElement | null>(null);
  const live = useLiveText(job.id);
  const now = useNow();
  const drafting = live !== null && deliverable !== undefined && fileOfDraft(job, live) === deliverable.id;
  return (
    <div ref={setBench} className={styles.bench} data-shape="none">
      <div className={styles.column}>
        <div className={styles.bar}>{bar ?? <h2 className={styles.barTitle}>The work</h2>}</div>
        <div className={styles.work}>
          <OutcomeOrNotice />
          {drafting && deliverable ? (
            <Sheet className={sheetStyles.paper}>
              <LiveDraft deliverable={deliverable.id} />
            </Sheet>
          ) : (
            <div className={styles.nothing} data-ended={ended || undefined}>
              <h2>{ended ? "No file came of this job" : "Nothing is written yet"}</h2>
              {deliverable && !ended && <p className="quiet">{`${deliverable.title} is planned, and not started.`}</p>}
            </div>
          )}
          {job.sources.length > 0 && (
            <section className={styles.found} aria-label="Read so far">
              <h3>Read so far</h3>
              <ul>
                {job.sources.toReversed().map((source) => (
                  <li key={source.id}>
                    <TextButton onClick={() => go({ source: source.id })}>{source.title}</TextButton>
                    <span className="quiet small">
                      {sourceWords(source, "", now)}, read <When at={source.retrieved_at} />
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
      <EvidenceRail sheet={null} bench={bench} claims={job.claims} placed={false} empty={ended ? "No evidence was kept." : "Evidence appears here as it is found."} />
    </div>
  );
}
