import { Fragment, useRef } from "react";
import { MARKER } from "@/lib/manuscript/marks";
import { Button } from "./Button";
import { useCopying } from "./Copyable";
import styles from "./Manuscript.module.css";
import { ClaimMarker } from "./ManuscriptClaims";

/** Words that somebody will send, in a fence named `copy`: as they stand, line by line, with one button that takes just them. */
export function WordsToSend({ text, drafting }: { text: string; drafting: boolean }) {
  const words = useRef<HTMLDivElement>(null);
  const { said, copy } = useCopying(text.replaceAll(MARKER, "").trim(), words);
  return (
    <div className={styles.toSend}>
      <div ref={words} dir="auto">
        {/* Every other part is the number of a claim. */}
        {text.trim().split(MARKER).map((part, at) => (
          // oxlint-disable-next-line react/no-array-index-key -- a part is its place
          <Fragment key={at}>{at % 2 === 0 ? part : <ClaimMarker claim={Number(part)} />}</Fragment>
        ))}
      </div>
      {!drafting && (
        <p>
          <Button size="lesser" onClick={copy}>
            Copy
          </Button>
          <span role="status">{said}</span>
        </p>
      )}
    </div>
  );
}
