import { useEffect, useMemo, useRef } from "react";
import type { Check, Claim } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Leader } from "@/components/Leader";
import { Panel } from "@/components/Panel";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useProof } from "../proof";
import { CheckNote } from "./CheckNote";
import { ClaimNote } from "./ClaimNote";
import styles from "./Evidence.module.css";
import { claimId, useMargin } from "./margin";

export interface EvidenceRailProps {
  sheet: HTMLElement | null;
  bench: HTMLElement | null;
  /** In the order of the text. */
  claims: readonly Claim[];
  /** False when the sheet is a picture, a frame or a grid, so notes cannot stand beside their words. */
  placed: boolean;
  /** The check to show the proof of while nothing else is chosen, because its file has failed it. */
  standing?: Check | undefined;
  /** Where a claim is, when that is known without its words: "Slide 2". */
  placeOf?: ((claim: number) => string | undefined) | undefined;
  /** What to say when nothing in this file has evidence. */
  empty: string;
}

/** The right margin: a note for each claim, level with the words it belongs to. */
export function EvidenceRail({ sheet, bench, claims, placed, standing, placeOf, empty }: EvidenceRailProps) {
  const { job, search, go, open } = useProof();
  const isPhone = useIsPhone();
  const check = job.checks.find((each) => each.id === search.check) ?? (search.claim === undefined ? standing : undefined);
  const selected = job.claims.find((claim) => claim.number === search.claim);
  // Evidence that this file does not cite can still be opened, from the working of a calculation.
  const listed = useMemo(() => (selected && !claims.includes(selected) ? [selected, ...claims] : claims), [claims, selected]);
  const ids = useMemo(() => [...(check ? [check.id] : []), ...listed.map((claim) => claimId(claim.number))], [check, listed]);
  const current = check?.id ?? (selected ? claimId(selected.number) : null);
  const beside = placed && !isPhone;
  // A cell of a workbook can be measured even though its claims cannot.
  const level = !placed && !isPhone && check !== undefined;
  const margin = useMargin({ sheet, bench, ids, current, enabled: beside || level, pageScrolls: isPhone });
  const { reach, scrollTo } = margin;

  // An address with a claim in it opens at that claim, and so does choosing one anywhere else.
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (current !== null && !sheet) return;
    if (current !== null && current !== shown.current) scrollTo(current);
    shown.current = current;
  }, [current, sheet, scrollTo]);

  // On a phone the notes are a list under the passage, which opens at the one that was asked for.
  const notes = useRef<HTMLOListElement>(null);
  const opened = isPhone && search.panel === "evidence" && sheet !== null;
  useEffect(() => {
    if (opened && current !== null) notes.current?.querySelector("[data-current]")?.scrollIntoView({ block: "start" });
  }, [opened, current]);

  const select = (claim: Claim) => {
    const again = search.claim === claim.number && !check;
    const id = claimId(claim.number);
    if (again && beside && !reach.near.some((each) => each.id === id)) scrollTo(id);
    else go({ claim: again ? undefined : claim.number, check: undefined });
  };
  const jump = (id: string | undefined) => {
    if (id === undefined) return;
    if (id.startsWith("claim-")) go({ claim: Number(id.slice(6)), check: undefined });
    scrollTo(id);
  };

  const near = new Set(reach.near.map(({ id }) => id));
  const drawn = beside ? ids.filter((id) => near.has(id) || id === current) : ids;
  const noteFor = (id: string) => listed.find((claim) => claimId(claim.number) === id);

  return (
    <Panel
      title={check && !beside ? "Proof" : "Evidence"}
      aside={beside && <Beyond earlier={reach.earlier} later={reach.later} onJump={jump} />}
      open={search.panel === "evidence"}
      onClose={() => open(undefined)}
      className={styles.rail}
    >
      {ids.length === 0 ? (
        <p className={styles.empty}>{empty}</p>
      ) : (
        <div ref={margin.rail} className={beside ? styles.placed : margin.leader ? styles.level : styles.listed}>
          {margin.leader && (
            <svg className={styles.leaders} aria-hidden="true">
              <Leader name={current ?? ""} {...margin.leader} tone={check?.status === "failed" ? "failed" : "evidence"} />
            </svg>
          )}
          <ol ref={notes}>
            {drawn.map((id) => {
              const claim = noteFor(id);
              const isCurrent = id === current;
              return (
                <li key={id}>
                  <article
                    ref={margin.place(id)}
                    className={styles.note}
                    data-current={isCurrent || undefined}
                    data-failed={(!claim && check?.status === "failed") || undefined}
                  >
                    {claim ? (
                      <ClaimNote
                        claim={claim}
                        current={isCurrent}
                        away={beside && isCurrent && !near.has(id) && claims.includes(claim)}
                        spelled={!placed}
                        place={placeOf?.(claim.number)}
                        onSelect={() => select(claim)}
                      />
                    ) : (
                      check && <CheckNote check={check} />
                    )}
                  </article>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </Panel>
  );
}

interface BeyondProps {
  earlier: readonly string[];
  later: readonly string[];
  onJump: (id: string | undefined) => void;
}

/** Notes whose words are off the screen, as two counts that lead to the nearest of them. */
function Beyond({ earlier, later, onJump }: BeyondProps) {
  return (
    <span className={styles.beyond}>
      {earlier.length > 0 && <TextButton onClick={() => onJump(earlier.at(-1))}>{`${earlier.length} above`}</TextButton>}
      {later.length > 0 && <TextButton onClick={() => onJump(later[0])}>{`${later.length} below`}</TextButton>}
    </span>
  );
}
