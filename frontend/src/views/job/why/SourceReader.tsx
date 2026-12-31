import { useEffect, useMemo, useRef, useState } from "react";
import type { Evidence, SourceText } from "@/api/contract";
import { useSourceText } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { When } from "@/components/When";
import type { TextRange } from "@/lib/findWords";
import { searchable } from "@/lib/findWords";
import { count } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { useProof } from "../proof";
import { OriginalLink, sourceWords } from "./Passage";
import styles from "./SourceReader.module.css";

interface Quoted extends TextRange {
  claim: number;
  passage: Evidence;
}

/** The stored text of a source, open at the passage, with every other passage the job took from it. */
export function SourceReader() {
  const { job, search, go } = useProof();
  const source = job.sources.find((each) => each.id === search.source);
  const text = useSourceText(job.id, source?.id);
  return (
    <Dialog open={search.source !== undefined} onClose={() => go({ source: undefined })} title={source?.title ?? "This source is no longer here"} wide>
      {source ? (
        <Loaded query={text} reading="Reading the source">
          {(found) => <Text key={source.id} found={found} />}
        </Loaded>
      ) : (
        <p>It may have been deleted with the file it came from.</p>
      )}
    </Dialog>
  );
}

/** Offsets come first, and are checked against the words, because a source can have been read again. */
export function placeIn(text: string, passage: Evidence, find: (words: string) => TextRange | null): TextRange | null {
  if (passage.start !== null && passage.end !== null) {
    const there = text.slice(passage.start, passage.end);
    if (there.replaceAll(/\s+/g, " ").trim() === passage.quote.replaceAll(/\s+/g, " ").trim()) return { from: passage.start, to: passage.end };
  }
  return find(passage.quote);
}

function Text({ found: { source, text } }: { found: SourceText }) {
  const { job, search } = useProof();
  const now = useNow();
  const quoted = useMemo(() => {
    const find = searchable(text);
    const all = job.claims.flatMap((claim) =>
      claim.evidence
        .filter((passage) => passage.source_id === source.id)
        .flatMap((passage): Quoted[] => {
          const place = placeIn(text, passage, find);
          return place ? [{ ...place, claim: claim.number, passage }] : [];
        }),
    );
    return all.toSorted((a, b) => a.from - b.from);
  }, [job.claims, source.id, text]);
  const [at, setAt] = useState(() => Math.max(0, quoted.findIndex((each) => each.claim === search.claim)));
  const box = useRef<HTMLDivElement>(null);
  const current = quoted[at];
  const wanted = job.claims.find((claim) => claim.number === search.claim);
  const lost = wanted?.evidence.some((passage) => passage.source_id === source.id) && !quoted.some((each) => each.claim === search.claim);

  useEffect(() => {
    box.current?.querySelector("mark[data-now]")?.scrollIntoView({ block: "center" });
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- the mark is found again for each passage
  }, [current]);

  const claim = job.claims.find((each) => each.number === current?.claim);
  return (
    <div className={styles.reader}>
      <div className={styles.about}>
        <p className="quiet small">
          {sourceWords(source, current?.passage.locator ?? "", now)}. Read <When at={source.retrieved_at} />.{" "}
          <OriginalLink source={source} />
        </p>
        {lost && <p>{`The words quoted for statement ${search.claim} are not in this text.`}</p>}
        {claim && !lost && (
          <p>
            Behind statement {claim.number}: <q>{claim.text}</q>
          </p>
        )}
        {quoted.length > 1 && (
          <p className={styles.steps}>
            <span className="quiet">{`Passage ${at + 1} of ${count(quoted.length, "passage")}`}</span>
            <TextButton disabled={at === 0} onClick={() => setAt(at - 1)}>
              Previous
            </TextButton>
            <TextButton disabled={at === quoted.length - 1} onClick={() => setAt(at + 1)}>
              Next
            </TextButton>
          </p>
        )}
      </div>
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, so a keyboard has to reach it */}
      <div ref={box} className={styles.text} tabIndex={0} role="region" aria-label="Text of the source">
        <Marked text={text} quoted={quoted} current={current} />
      </div>
    </div>
  );
}

/** Passages may overlap. The current one is drawn whole, and gives way to no other. */
function Marked({ text, quoted, current }: { text: string; quoted: readonly Quoted[]; current: Quoted | undefined }) {
  const kept: Quoted[] = current ? [current] : [];
  for (const each of quoted) if (kept.every((other) => each.to <= other.from || other.to <= each.from)) kept.push(each);
  kept.sort((a, b) => a.from - b.from);
  let end = 0;
  return (
    <p>
      {kept.map((each) => {
        const before = text.slice(end, each.from);
        end = each.to;
        return (
          <span key={each.from}>
            {before}
            <mark data-now={each === current || undefined}>{text.slice(each.from, each.to)}</mark>
          </span>
        );
      })}
      {text.slice(end)}
    </p>
  );
}
