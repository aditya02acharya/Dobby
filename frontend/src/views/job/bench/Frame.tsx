import type { ReactNode } from "react";
import { TextButton } from "@/components/Button";
import { useIsNarrow, useIsPhone } from "@/lib/useMediaQuery";
import { useLookCount } from "../digest/Looks";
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

/** The work in the middle and why it is so at the right. Where there is no room for both, *Why* opens when something is chosen. */
export function Frame({ shape, bar, beside, children }: FrameProps) {
  const { job, search, ended, go } = useProof();
  const looks = useLookCount();
  const isNarrow = useIsNarrow();
  const isPhone = useIsPhone();
  const shown = !isNarrow || isPhone || search.panel === "evidence" || chosenIn(job, search) !== null;
  return (
    <div className={styles.bench} data-shape={shape} data-why={shown || undefined}>
      <div className={styles.scroll}>
        <div className={styles.column}>
          <div className={styles.bar}>
            {bar}
            {!shown && (
              <TextButton className="small" onClick={() => go({ panel: "evidence" })}>
                {!ended || looks === 0 ? "Why" : "Look at"}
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
