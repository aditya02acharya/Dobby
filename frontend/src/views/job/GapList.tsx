import { useState } from "react";
import type { Check, Gap } from "@/api/contract";
import { useRerunCheck } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import type { Verb } from "./gaps";
import { opensWith, partsOf, toldWords } from "./gaps";
import styles from "./Outcome.module.css";
import { useProof } from "./proof";
import { CheckActs, mayAccept, Waive } from "./why/CheckActs";

/** So many are read at a glance. One more is not worth a press. */
const AT_ONCE = 3;

export interface GapListProps {
  gaps: readonly Gap[];
  /** False where one button does it for all of them. */
  acts?: boolean;
  /** The sentence above the list. What it says of the first gap is not said again. */
  headline?: string;
  onGo?: () => void;
}

/** What is wrong with a result and what a person can do about it, the heaviest first. */
export function GapList({ gaps, acts = true, headline = "", onGo }: GapListProps) {
  const shown = gaps.length > AT_ONCE + 1 ? gaps.slice(0, AT_ONCE) : gaps;
  const rest = gaps.slice(shown.length);
  const item = (gap: Gap, index: number) => (
    <Item key={`${gap.check_id} ${gap.text}`} gap={gap} acts={acts} isSaid={index === 0 && opensWith(headline, gap)} onGo={onGo} />
  );
  return (
    <div>
      <ul className={styles.gaps}>{shown.map(item)}</ul>
      {rest.length > 0 && (
        <details className={styles.more}>
          <summary>{`${rest.length} more`}</summary>
          <ul className={styles.gaps}>{rest.map((gap) => item(gap, -1))}</ul>
        </details>
      )}
    </div>
  );
}

interface ItemProps {
  gap: Gap;
  acts: boolean;
  isSaid: boolean;
  onGo: (() => void) | undefined;
}

function Item({ gap, acts, isSaid, onGo }: ItemProps) {
  const { job, ended, mayAct, go, open } = useProof();
  const [accepting, setAccepting] = useState(false);
  const line = job.brief.clauses.find((clause) => clause.id === gap.clause_id);
  const check = job.checks.find((each) => each.id === gap.check_id);
  const hasMore = check !== undefined && (check.proofs.length > 0 || check.summary !== "" || gap.finding !== "");
  // While it works, Dobby sees to it.
  const canAct = acts && ended && mayAct;
  const look = (panel: "brief" | "evidence") => {
    go({ why: undefined, clause: line?.id, check: gap.check_id ?? undefined, claim: undefined });
    open(panel);
    onGo?.();
  };
  return (
    <li>
      {!isSaid && <p>{gap.text}</p>}
      <p className="quiet">
        {canAct && gap.to_do && (
          <>
            <ToDo gap={gap} check={check} onAccept={() => setAccepting(true)} />{" "}
          </>
        )}
        {line ? (
          <TextButton onClick={() => look("brief")}>Line {line.number}</TextButton>
        ) : (
          hasMore && (
            <TextButton aria-label={`Why: ${gap.text}`} onClick={() => look("evidence")}>
              Why
            </TextButton>
          )
        )}
      </p>
      {canAct && accepting && check && <Waive check={check} also={gap.also} onClose={() => setAccepting(false)} />}
      {/* Outcomes of before say only what is wrong. */}
      {canAct && !gap.to_do && check && <CheckActs check={check} also={gap.also} />}
    </li>
  );
}

/** "*Tell Dobby* to correct the total, or *accept it*." The sentence says what can be done, and does it. */
function ToDo({ gap, check, onAccept }: { gap: Gap; check: Check | undefined; onAccept: () => void }) {
  const { job, instruct } = useProof();
  const rerun = useRerunCheck(job.id);
  const acts: Record<Verb, (() => void) | undefined> = {
    tell: () =>
      instruct({
        passage: gap.text,
        words: toldWords(gap.to_do),
        ...(gap.clause_id && { clauseId: gap.clause_id }),
        ...(check?.deliverable_id && { deliverableId: check.deliverable_id }),
      }),
    accept: check && mayAccept(check) ? onAccept : undefined,
    again: check && (() => !rerun.isPending && rerun.mutate(check.id)),
  };
  return (
    <>
      {partsOf(gap.to_do).map(({ words, verb }) => {
        const act = verb && acts[verb];
        return act ? (
          <TextButton key={words} aria-label={`${words}: ${gap.text}`} onClick={act}>
            {words}
          </TextButton>
        ) : (
          words
        );
      })}
      {rerun.error && <Problem error={rerun.error} />}
    </>
  );
}

/** "1 check had nothing to look at", with which. */
export function IdleGaps({ gaps }: { gaps: readonly Gap[] }) {
  if (gaps.length === 0) return null;
  return (
    <details className={styles.more}>
      <summary>{`${count(gaps.length, "check")} had nothing to look at`}</summary>
      <GapList gaps={gaps} acts={false} />
    </details>
  );
}
