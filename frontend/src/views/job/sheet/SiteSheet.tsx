import { useCallback, useEffect, useRef, useState } from "react";
import type { Deliverable } from "@/api/contract";
import { siteUrl, useHasSite } from "@/api/deliverables";
import { Button, TextButton } from "@/components/Button";
import { readMessage, toPage } from "@/lib/pointing";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useProof } from "../proof";
import { NoPreview } from "./NoPreview";
import styles from "./Pages.module.css";

export interface SiteSheetProps {
  deliverable: Deliverable;
  version: number;
  /** There is a newer version. It would begin the page anew, so somebody has to ask for it. */
  onNew?: (() => void) | undefined;
}

const none: readonly never[] = [];

/**
 * A page, running. The frame has no access to Dobby, to the network or to this page. A person can
 * point at a part of it, and the instruction they write is then about that part.
 */
export function SiteSheet({ deliverable, version, onNew }: SiteSheetProps) {
  const { job, mayAct, about, instruct } = useProof();
  const isPhone = useIsPhone();
  const [narrow, setNarrow] = useState(false);
  const [full, setFull] = useState(false);
  const [pointing, setPointing] = useState(false);
  const [failed, setFailed] = useState<{ version: number; text: string } | null>(null);
  /** On a phone the page is loaded when somebody opens it, and then stays as they left it. */
  const [opened, setOpened] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const hasSite = useHasSite(job.id, deliverable.id, version, true);
  const places = (about?.deliverableId === deliverable.id && about.places) || none;

  const tell = useCallback(() => {
    // A frame without an origin of its own can only be reached with "*". Nothing in this is secret.
    frame.current?.contentWindow?.postMessage(toPage(pointing, places), "*");
  }, [pointing, places]);
  useEffect(tell, [tell]);

  const leave = useCallback(() => {
    if (pointing) setPointing(false);
    else setFull(false);
  }, [pointing]);

  useEffect(() => {
    const listen = (event: MessageEvent) => {
      if (event.source === null || event.source !== frame.current?.contentWindow) return;
      const message = readMessage(event.data);
      if (message?.kind === "escape") leave();
      if (message?.kind === "failed") setFailed({ version, text: message.text });
      // One that was not asked for is only a page trying to put words into the field.
      if (message?.kind !== "pointed" || !pointing) return;
      setPointing(false);
      setFull(false);
      const others = places.filter(({ selector }) => selector !== message.place.selector);
      instruct({ deliverableId: deliverable.id, places: [...others, message.place] });
    };
    addEventListener("message", listen);
    return () => removeEventListener("message", listen);
  }, [pointing, places, instruct, leave, deliverable.id, version]);

  // On a phone nobody looks at a page that is closed, and one that is out of date is not to be downloaded.
  const closed = isPhone && !full;
  useEffect(() => {
    if (closed) onNew?.();
  }, [closed, onNew]);

  useEffect(() => {
    if (!full) return undefined;
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    box.current?.focus();
    const covered = around(box.current);
    for (const each of covered) each.inert = true;
    return () => {
      document.body.style.overflow = before;
      for (const each of covered) each.inert = false;
    };
  }, [full]);

  if (hasSite.data === false || hasSite.error) return <NoPreview filename={deliverable.filename} />;
  const address = siteUrl(job.id, deliverable.id, version, "");
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Escape leaves the full window from anywhere in it
    <section
      ref={box}
      className={styles.site}
      aria-label={full ? `${deliverable.title}, in the full window` : `${deliverable.title}, running`}
      data-full={full || undefined}
      tabIndex={-1}
      onKeyDown={(event) => {
        if (event.key === "Escape") leave();
      }}
    >
      {isPhone && !full ? (
        <Button
          onClick={() => {
            setOpened(true);
            setFull(true);
          }}
        >Open the page</Button>
      ) : (
        <div className={styles.widths}>
          {!full && (
            <>
              <TextButton aria-pressed={!narrow} onClick={() => setNarrow(false)}>
                Full width
              </TextButton>
              <TextButton aria-pressed={narrow} onClick={() => setNarrow(true)}>
                As on a phone
              </TextButton>
            </>
          )}
          {onNew && <TextButton onClick={onNew}>Show the new version</TextButton>}
          <TextButton onClick={() => setFull(!full)}>{full ? "Back to the job" : "Full window"}</TextButton>
          {mayAct && (
            <span className={styles.pointing}>
              {pointing && <span role="status">Tap the part you mean</span>}
              <TextButton aria-pressed={pointing} onClick={() => setPointing(!pointing)}>
                {pointing ? "Stop pointing" : places.length > 0 ? "Point at something else" : "Point at something"}
              </TextButton>
            </span>
          )}
        </div>
      )}
      {(!isPhone || opened) && (
        <div className={styles.frame} hidden={isPhone && !full} data-narrow={(narrow && !full) || undefined}>
          <iframe ref={frame} title={`${deliverable.title}, running`} src={address} sandbox="allow-scripts allow-forms allow-modals" onLoad={tell} />
        </div>
      )}
      {failed?.version === version && <p role="status">{`The page reports a fault: ${failed.text}`}</p>}
    </section>
  );
}

/** All that lies behind something that fills the window, so that a keyboard cannot wander into it. */
function around(front: HTMLElement | null): HTMLElement[] {
  const behind: HTMLElement[] = [];
  for (let at = front; at?.parentElement && at !== document.body; at = at.parentElement) {
    for (const each of at.parentElement.children) if (each !== at && each instanceof HTMLElement && !each.inert) behind.push(each);
  }
  return behind;
}
