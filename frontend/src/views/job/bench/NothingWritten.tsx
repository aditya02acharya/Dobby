import type { ReactNode } from "react";
import type { Action, Claim, Deliverable, JobDetail } from "@/api/contract";
import { Decide } from "../digest/Decide";
import { useProof } from "../proof";
import { Suggested } from "../Suggested";
import { LiveDraft } from "../sheet/ManuscriptSheet";
import { TextButton } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { fileOfDraft, useLiveText } from "@/events/live";
import { attachedFiles, readContent } from "@/views/approval/content";
import { AsSent } from "@/views/approval/Letter";
import sheetStyles from "../sheet/Sheet.module.css";
import { Sources } from "../why/Sources";
import styles from "./Bench.module.css";
import { Frame } from "./Frame";

/** Before there is a file: what the job is doing and what it has read. There is no sheet, because there is no work yet. */
export function NothingWritten({ bar, deliverable }: { bar?: ReactNode; deliverable?: Deliverable }) {
  const { job, ended, go } = useProof();
  const live = useLiveText(job.id);
  const drafting = live !== null && deliverable !== undefined && fileOfDraft(job, live) === deliverable.id;
  const cause = causeSoFar(job);
  // What went out, or would, is the work of a job without a file.
  const letters = ended ? job.actions.filter(({ status }) => LEAVES.has(status)) : [];
  return (
    <Frame shape="none" bar={bar ?? <h2 className={styles.barTitle}>The work</h2>}>
      <Decide />
      {drafting && deliverable ? (
        <Sheet className={sheetStyles.paper}>
          <LiveDraft deliverable={deliverable.id} />
        </Sheet>
      ) : letters.length > 0 ? (
        <div className={styles.letters}>
          {letters.map((action) => (
            <AsSent key={action.id} content={readContent(action)} files={attachedFiles(job.id, action)} crop={null} />
          ))}
        </div>
      ) : ended ? null : (
        <div className={styles.nothing}>
          <h2>Nothing is written yet</h2>
          {cause ? (
            <p className="pencil">
              Cause so far: <TextButton onClick={() => go({ claim: cause.number, check: undefined })}>{cause.text}</TextButton>
            </p>
          ) : (
            deliverable && <p className="quiet">{`${deliverable.title} is planned, and not started.`}</p>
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

const LEAVES: ReadonlySet<Action["status"]> = new Set(["proposed", "approved", "executing", "confirmed", "unknown"]);

/** While something is being repaired: the first statement that rests on a line of what was handed over for it. */
export function causeSoFar({ claims, sources, materials }: JobDetail): Claim | undefined {
  const broken = new Set(materials.filter(({ use }) => use === "change").map(({ id }) => id));
  const read = new Set(sources.filter(({ file_id: file }) => file && broken.has(file)).map(({ id }) => id));
  return claims.find((claim) => claim.evidence.some((passage) => read.has(passage.source_id)));
}
