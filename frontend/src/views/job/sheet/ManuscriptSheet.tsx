import { useCallback, useEffect, useMemo, useState } from "react";
import type { Claim, Deliverable, DeliverableContent } from "@/api/contract";
import { pictureUrl } from "@/api/deliverables";
import { Manuscript } from "@/components/Manuscript";
import { Sheet } from "@/components/Sheet";
import { fileOfDraft, useLiveText } from "@/events/live";
import type { Answers } from "@/lib/clauses";
import { speaks } from "@/lib/speaks";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useProof } from "../proof";
import { useDeciding } from "../digest/deciding";
import { placesIn } from "../digest/spots";
import { faultsIn, saidAbout } from "./notes";
import { ClauseNumbers } from "./ClauseNumbers";
import { SelectionVerbs } from "./SelectionVerbs";
import styles from "./Sheet.module.css";

export interface ManuscriptSheetProps {
  deliverable: Deliverable;
  content: DeliverableContent;
  claims: readonly Claim[];
  answers: Answers;
}

const none: ReadonlySet<number> = new Set();

/** A text with its claims underlined, the lines of the brief it answers, and what is being written now. */
export function ManuscriptSheet({ deliverable, content, claims, answers }: ManuscriptSheetProps) {
  const { job, search, ended, go, open } = useProof();
  const [sheet, setSheet] = useState<HTMLElement | null>(null);
  const isNewest = content.version === deliverable.current_version;
  // A passage the person took out stays locked too, so that it does not come back. It is not in the text.
  const locked = useMemo(() => deliverable.locked.filter((passage) => !passage.removed), [deliverable.locked]);
  const { digest, isPlain, looks } = useDeciding();
  const spots = useMemo(
    () =>
      placesIn(digest, content).flatMap(({ key, spot: { kind, text_start: start, text_end: end } }) =>
        kind === "words" && start !== null && end !== null ? [{ key, start, end }] : [],
      ),
    [digest, content],
  );
  const version = deliverable.versions.find(({ number }) => number === content.version);
  const drawn = useMemo(() => {
    if (!version || !isNewest || ended) return { spots, looks };
    const text = content.text ?? "";
    const [faults, said] = [faultsIn(job, deliverable.id, text), saidAbout(job, deliverable.id, version, text)];
    return { spots: [...spots, ...faults.spots, ...said.spots], looks: new Map([...looks, ...faults.looks, ...said.looks]) };
  }, [job, deliverable.id, version, isNewest, ended, content.text, spots, looks]);
  const isPhone = useIsPhone();
  const current = search.check === undefined ? search.claim : undefined;
  // An address with a statement in it opens there, and so does choosing one anywhere else.
  const covered = isPhone && search.panel !== undefined;
  useEffect(() => {
    if (current === undefined) return undefined;
    const words = sheet?.querySelector(`sup[data-claim="${current}"]`);
    const show = () => words?.scrollIntoView({ block: covered ? "start" : "nearest" });
    show();
    // Blocks out of sight have a height that is only guessed, so in a long text the first try can miss.
    const again = requestAnimationFrame(() => {
      show();
      last = requestAnimationFrame(show);
    });
    let last = 0;
    return () => {
      cancelAnimationFrame(again);
      cancelAnimationFrame(last);
    };
  }, [sheet, current, covered]);
  const onClaim = useCallback(
    (claim: number) => {
      go({ claim, check: undefined });
      open("evidence");
    },
    [go, open],
  );
  const pictureAddress = useCallback(
    (name: string) => pictureUrl(job.id, content.deliverable_id, content.version, name),
    [job.id, content.deliverable_id, content.version],
  );
  return (
    <>
      <Sheet ref={setSheet} className={styles.paper}>
        <Manuscript
          text={content.text ?? ""}
          marks={content.marks}
          claims={claims}
          locked={locked}
          currentClaim={current ?? null}
          spots={drawn.spots}
          looks={drawn.looks}
          // A digest has settled what became of a statement in doubt. Without one each says it for itself.
          {...(isPlain && ended && { says: speaks })}
          relatedClaims={(search.clause === undefined ? undefined : answers.claims.get(search.clause)) ?? none}
          onClaim={onClaim}
          pictureAddress={pictureAddress}
        />
        <ClauseNumbers sheet={sheet} places={answers.places} />
        <SelectionVerbs sheet={sheet} deliverable={deliverable.id} text={content.text ?? ""} />
      </Sheet>
      {isNewest && <LiveDraft deliverable={deliverable.id} />}
    </>
  );
}

/**
 * What is being written is always the whole file, so it has a sheet of its own. Drawn apart also so
 * that new words several times a second do not draw the text before it again.
 */
export function LiveDraft({ deliverable }: { deliverable: string | null }) {
  const { job } = useProof();
  const live = useLiveText(job.id);
  if (!live || fileOfDraft(job, live) !== deliverable) return null;
  return (
    <Sheet className={`${styles.paper} ${styles.drafting}`}>
      <p>Being written now. Not saved, not checked.</p>
      <Manuscript text={live.text} drafting />
    </Sheet>
  );
}
