import type { ReactNode } from "react";
import type { Deliverable } from "@/api/contract";
import { Sheet } from "@/components/Sheet";
import { fileOfDraft, useLiveText } from "@/events/live";
import { attachedFiles, readContent } from "@/views/approval/content";
import { AsSent } from "@/views/approval/Letter";
import { lettersOf } from "../brief/standing";
import { Decide } from "../digest/Decide";
import { useProof } from "../proof";
import { LiveDraft } from "../sheet/ManuscriptSheet";
import { isProse } from "../sheet/shape";
import sheetStyles from "../sheet/Sheet.module.css";
import { Suggested } from "../Suggested";
import styles from "./Bench.module.css";
import { FoundSoFar } from "./FoundSoFar";
import { Frame } from "./Frame";

/** Before there is a file: the text as it comes, or what was found for it. There is no sheet, because there is no work yet. */
export function NothingWritten({ bar, panel, deliverable }: { bar?: ReactNode; panel?: (content: ReactNode) => ReactNode; deliverable?: Deliverable }) {
  const { job, ended } = useProof();
  const live = useLiveText(job.id);
  // The source of a page, a picture or a program is nothing to look at.
  const drafting = live !== null && deliverable !== undefined && isProse(deliverable) && fileOfDraft(job, live) === deliverable.id;
  // What went out, or would, is the work of a job without a file.
  const letters = ended || job.deliverables.length === 0 ? lettersOf(job) : [];
  const seen = drafting ? (
    <Sheet className={sheetStyles.paper}>
      <LiveDraft deliverable={deliverable.id} />
    </Sheet>
  ) : letters.length > 0 ? (
    <div className={styles.letters}>
      {letters.map((action) => (
        <AsSent key={action.id} content={readContent(action)} files={attachedFiles(job.id, action)} crop={null} />
      ))}
    </div>
  ) : (
    !ended && <FoundSoFar />
  );
  return (
    <Frame shape="none" bar={bar ?? <h2 className={styles.barTitle}>The work</h2>}>
      <Decide />
      {panel ? panel(seen) : seen}
      <Suggested />
    </Frame>
  );
}
