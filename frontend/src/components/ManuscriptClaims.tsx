import type { MouseEvent, ReactNode } from "react";
import { createContext, use, useEffect, useRef } from "react";
import type { Claim } from "@/api/contract";
import type { Standing } from "@/lib/evidence";
import { claimStanding } from "@/lib/evidence";
import { speaks } from "@/lib/speaks";
import styles from "./Manuscript.module.css";

export interface ClaimContext {
  claims: ReadonlyMap<number, Claim>;
  current: number | null;
  related: ReadonlySet<number>;
  select: ((claim: number) => void) | undefined;
  says: ((claim: Claim) => string) | undefined;
}

/** What every underline and number in a manuscript needs to know. */
export const Claims = createContext<ClaimContext>({
  claims: new Map(),
  current: null,
  related: new Set(),
  select: undefined,
  says: undefined,
});

/** In milliseconds: a second click within this time means the words, and not what is behind them. */
const SECOND_CLICK = 300;

/** Words with claims behind them. `claims` holds their numbers, "4 5". */
export function ClaimWords({ claims: numbers, children }: { claims: string; children?: ReactNode }) {
  const { claims, current, related, select } = use(Claims);
  const behind = numbers.split(" ").map(Number);
  const opening = useRef<number>(undefined);
  useEffect(() => () => clearTimeout(opening.current), []);
  // The number after the words is the button. Clicking the words is a shortcut for a mouse, which
  // must not get in the way of selecting them: opening a column or scrolling after the first of two
  // clicks would put other words under the second.
  const onClick = (event: MouseEvent) => {
    clearTimeout(opening.current);
    if (!select || event.detail > 1 || !getSelection()?.isCollapsed) return;
    event.stopPropagation();
    // Words with two claims behind them: a second click moves on to the next one.
    const next = current === null ? 0 : behind.indexOf(current) + 1;
    opening.current = window.setTimeout(() => select(behind[next % behind.length]!), SECOND_CLICK);
  };
  return (
    // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
    <span
      className={styles.claim}
      data-claim={numbers}
      data-standing={worstStanding(behind.map((number) => claims.get(number)))}
      data-current={(current !== null && behind.includes(current)) || undefined}
      data-related={behind.some((number) => related.has(number)) || undefined}
      data-live={select ? "" : undefined}
      onClick={onClick}
    >
      {children}
    </span>
  );
}

function worstStanding(claims: readonly (Claim | undefined)[]): Standing {
  const standings = new Set(claims.map((claim) => (claim ? claimStanding(claim) : "unjudged")));
  return (["wrong", "partial", "unjudged", "sound"] as const).find((each) => standings.has(each)) ?? "own";
}

export function ClaimMarker({ claim }: { claim: number }) {
  const { claims, current, select } = use(Claims);
  const record = claims.get(claim);
  const label = [`Statement ${claim}`, record && speaks(record)].filter(Boolean).join(". ");
  if (!select) {
    return (
      <sup className={styles.marker} data-claim={claim} aria-label={label} role="img">
        {claim}
      </sup>
    );
  }
  return (
    <sup className={styles.marker} data-claim={claim} data-current={current === claim || undefined}>
      <button type="button" aria-label={label} aria-pressed={current === claim} onClick={() => select(claim)}>
        {claim}
      </button>
    </sup>
  );
}

/** What a reader has to know of the claims in the block above, where no margin says it. Nothing of those that hold. */
export function ClaimSays({ claims: numbers }: { claims: string }) {
  const { claims, says } = use(Claims);
  if (!says) return null;
  return numbers.split(" ").map((number) => {
    const claim = claims.get(Number(number));
    const words = claim && says(claim);
    return words ? (
      <p key={number} className={styles.says}>
        <b>{number}</b> {words}
      </p>
    ) : null;
  });
}
