import type { ReactNode } from "react";
import type { Claim, Deliverable, JobDetail } from "@/api/contract";
import { OutcomeOrNotice } from "../Outcome";
import { JobNeeds } from "../JobNeeds";
import { useProof } from "../proof";
import { Suggested } from "../Suggested";
import { LiveDraft } from "../sheet/ManuscriptSheet";
import { TextButton } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { fileOfDraft, useLiveText } from "@/events/live";
import sheetStyles from "../sheet/Sheet.module.css";
import { Sources } from "../why/Sources";
import { spokenOf } from "../why/Speaking";
import styles from "./Bench.module.css";
import { Frame } from "./Frame";

/** Before there is a file: what the job is doing and what it has read. There is no sheet, because there is no work yet. */
export function NothingWritten({ bar, deliverable }: { bar?: ReactNode; deliverable?: Deliverable }) {
  const { job, ended, go } = useProof();
  const live = useLiveText(job.id);
  const drafting = live !== null && deliverable !== undefined && fileOfDraft(job, live) === deliverable.id;
  const cause = causeSoFar(job);
  return (
    <Frame shape="none" bar={bar ?? <h2 className={styles.barTitle}>The work</h2>} spoken={{ ...spokenOf(job, job.claims), spelled: true }}>
      <JobNeeds />
      <OutcomeOrNotice />
      {drafting && deliverable ? (
        <Sheet className={sheetStyles.paper}>
          <LiveDraft deliverable={deliverable.id} />
        </Sheet>
      ) : (
        <div className={styles.nothing} data-ended={ended || undefined}>
          <h2>{ended ? "No file came of this job" : "Nothing is written yet"}</h2>
          {cause && !ended ? (
            <p className="pencil">
              Cause so far: <TextButton onClick={() => go({ claim: cause.number, check: undefined })}>{cause.text}</TextButton>
            </p>
          ) : (
            deliverable && !ended && <p className="quiet">{`${deliverable.title} is planned, and not started.`}</p>
          )}
        </div>
      )}
      {job.sources.length > 0 && (
        <section className={styles.found} aria-label="Read so far">
          <h3>Read so far</h3>
          <Sources />
        </section>
      )}
      <Suggested />
    </Frame>
  );
}

/** While something is being repaired: the first statement that rests on a line of what was handed over for it. */
export function causeSoFar({ claims, sources, materials }: JobDetail): Claim | undefined {
  const broken = new Set(materials.filter(({ use }) => use === "change").map(({ id }) => id));
  const read = new Set(sources.filter(({ file_id: file }) => file && broken.has(file)).map(({ id }) => id));
  return claims.find((claim) => claim.evidence.some((passage) => read.has(passage.source_id)));
}
