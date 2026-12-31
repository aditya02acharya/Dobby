import type { ReactNode } from "react";
import { TextButton } from "@/components/Button";
import { useIsNarrow, useIsPhone } from "@/lib/useMediaQuery";
import { count } from "@/lib/time";
import { useBeside } from "../digest/Looks";
import { useProof } from "../proof";
import { chosenIn, Why } from "../why/Why";
import styles from "./Bench.module.css";

export interface FrameProps {
  shape: string;
  bar: ReactNode;
  /** Something about the work that stands beside it, such as what a page asks. */
  beside?: ReactNode;
  children: ReactNode;
}

/**
 * The work in the middle and why it is so at the right. The work has the room of both while there is
 * nothing to say beside it, or no space for it: then the right column opens when something is chosen.
 */
export function Frame({ shape, bar, beside, children }: FrameProps) {
  const { job, search, go } = useProof();
  const { looks, found, minor } = useBeside();
  const isNarrow = useIsNarrow();
  const isPhone = useIsPhone();
  const hasMore = looks + minor > 0 || found;
  const shown = isPhone || search.panel === "evidence" || chosenIn(job, search) !== null || (!isNarrow && (hasMore || Boolean(beside)));
  const sources = job.sources.length;
  const opens = looks > 0 ? "Look at" : hasMore ? "What it found" : sources > 0 ? count(sources, "source") : "";
  return (
    <div className={styles.bench} data-shape={shape} data-why={shown || undefined}>
      <div className={styles.scroll}>
        <div className={styles.column}>
          <div className={styles.bar}>
            {bar}
            {!shown && opens && (
              <TextButton className={styles.opens} onClick={() => go({ panel: "evidence" })}>
                {opens}
              </TextButton>
            )}
          </div>
          <div className={styles.work}>
            {children}
            {isNarrow && beside}
          </div>
        </div>
      </div>
      {shown && <Why narrow={isNarrow} beside={isNarrow ? null : beside} />}
    </div>
  );
}
