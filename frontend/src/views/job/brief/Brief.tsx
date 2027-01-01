import { useMemo, useRef, useState } from "react";
import { useChangeCommand } from "@/api/rounds";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { Panel } from "@/components/Panel";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { StandMark } from "@/components/StandMark";
import { count } from "@/lib/time";
import { useDeciding } from "../digest/deciding";
import { useItems } from "../items";
import { useProof } from "../proof";
import { AskedThen } from "../rounds/Earlier";
import { Rounds } from "../rounds/Rounds";
import styles from "./Brief.module.css";
import { ClauseItem, TakenOut } from "./ClauseItem";
import { about } from "./Ledger";
import { MaterialPart, NotRead, WaysOfWorking } from "./MaterialPart";
import type { LineStanding } from "./standing";
import { isMade, ownFailures, readsLater, standingOf, tallyOf, unreadOf, whose, wordsOf } from "./standing";

/** The left margin: what was asked for and how each line of it stands, and what was handed over. */
export function Brief() {
  const { job, search, ended, open, earlier } = useProof();
  const list = useRef<HTMLOListElement>(null);
  /** Lines taken out on this visit, so that a slip can be undone where it happened. */
  const [takenOut, setTakenOut] = useState<ReadonlySet<string>>(new Set());
  const lines = useLines();
  const unread = unreadOf(job).length;
  const gone = job.brief.clauses.filter((clause) => !clause.active && takenOut.has(clause.id));

  return (
    <Panel title={<Title />} open={search.panel === "brief"} onClose={() => open(undefined)} className={styles.brief}>
      {lines.length > 0 && <Tally lines={lines} isOver={ended} unread={unread} />}
      <AskedThen />
      <NotRead />
      {lines.length + gone.length === 0 ? (
        <AsAsked />
      ) : (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- its buttons take the keys
        <ol ref={list} className={styles.clauses} aria-label="Lines" onKeyDown={(event) => moveBetween(event, list.current)}>
          {[...lines.map((line) => ({ clause: line.clause, line })), ...gone.map((clause) => ({ clause, line: null }))]
            // What is not met comes first, because in a long list nobody would find it.
            .toSorted((one, other) => Number(other.line?.state === "wrong") - Number(one.line?.state === "wrong") || one.clause.number - other.clause.number)
            .map(({ clause, line }) =>
              line ? <ClauseItem key={clause.id} line={line} onTakenOut={() => setTakenOut((now) => new Set(now).add(clause.id))} /> : <TakenOut key={clause.id} clause={clause} />,
            )}
          <Unread />
        </ol>
      )}
      <OwnChecks />
      <MaterialPart />
      <WaysOfWorking />
      {!earlier && <Rounds />}
    </Panel>
  );
}

/**
 * The same on a phone, between the question and the work while the job has not ended: all of it as
 * long as there is nothing to see yet, and then only what has news of its own.
 */
export function BriefInWork() {
  const { job, search, open } = useProof();
  const seesWork = isMade(job);
  const lines = useLines();
  const unread = unreadOf(job).length;
  const asks = useItems().length > 0;
  if (lines.length === 0) {
    return (
      <section className={styles.inWork} aria-label="How it stands">
        <h2>
          <Asked />
        </h2>
        <AsAsked />
        <OwnChecks />
        {/* The panel over it has the same, and only one of them can take a file. */}
        {search.panel !== "brief" && <MaterialPart />}
      </section>
    );
  }
  // One thing at a time: while a question stands above it, what was added since has to wait.
  const seen = seesWork ? lines.filter(({ state, isLate }) => state === "wrong" || (isLate && !asks)) : lines;
  return (
    <section className={styles.inWork} aria-label="How it stands">
      <div className={styles.inWorkHead}>
        <h2>
          <Asked />
        </h2>
        <TextButton onClick={() => open("brief")}>{`All ${count(lines.length + unread, "line")}`}</TextButton>
      </div>
      <Tally lines={lines} unread={unread} />
      {seen.length + unread > 0 && (
        <ol className={styles.clauses} aria-label="Lines with news">
          {seen.map((line) => (
            <ClauseItem key={line.clause.id} line={line} onTakenOut={() => open("brief")} />
          ))}
          <Unread />
        </ol>
      )}
      <OwnChecks />
    </section>
  );
}

export function useLines(): LineStanding[] {
  const { job, earlier, ended, mayAct } = useProof();
  const { digest } = useDeciding();
  const me = useSession().data?.person?.name;
  return useMemo(() => {
    const reader = { me, mayAct, digest: !ended || earlier || job.status === "cancelled" ? null : digest };
    return job.brief.clauses.filter(({ active }) => active).map((clause) => standingOf(job, clause, reader));
  }, [job, earlier, ended, mayAct, digest, me]);
}

/** The sum of the marks, which is the key to them too. It stays in sight while the list moves under it. */
function Tally({ lines, isOver = false, unread }: { lines: readonly LineStanding[]; isOver?: boolean; unread: number }) {
  return (
    <ul className={styles.tally} aria-label="How the lines stand">
      {tallyOf(lines, isOver, unread).map(({ state, words }) => (
        <li key={state}>
          <StandMark state={state} quiet />
          {words}
        </li>
      ))}
    </ul>
  );
}

/** What was said and nobody has read. It has no number, because it is no line yet. */
function Unread() {
  const { job, mayAct } = useProof();
  const change = useChangeCommand(job.id);
  const me = useSession().data?.person?.name;
  return (
    <>
      {unreadOf(job).map((command) => (
        <li key={command.id} className={styles.unread}>
          <StandMark state="open" />
          <div>
            <p className={`${styles.cut} ink`} dir="auto">
              {wordsOf(command) || "What you added"}
              {about(command, job)}
            </p>
            <p>
              {`${whose(command, me)} ${command.put_together ? "pressed" : "added"} this. ${readsLater(job)}`}{" "}
              {mayAct && (
                <TextButton aria-label={`Take it back: ${wordsOf(command)}`} disabled={change.isPending} onClick={() => change.mutate({ commandId: command.id, withdrawn: true })}>
                  Take it back
                </TextButton>
              )}
            </p>
            {change.error && <Problem error={change.error} />}
          </div>
        </li>
      ))}
    </>
  );
}

/** What Dobby checks in every job, only where it found something. */
function OwnChecks() {
  const failed = ownFailures(useProof().job);
  if (failed.length === 0) return null;
  return (
    <div className={`${styles.part} ${styles.own}`}>
      <h3>Not right yet</h3>
      <ul>
        {failed.map(({ id, name, summary }) => (
          <li key={id}>
            <StandMark state="wrong" />
            <span dir="auto">{summary || name}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Whoever asked reads "you". */
function Asked() {
  const { job } = useProof();
  const me = useSession().data?.person?.name;
  return me === undefined || job.requested_by === me ? "What you asked for" : "What was asked for";
}

/** Whom it is for and when it is good enough, for whoever asks. */
function Title() {
  const { audience, success } = useProof().job.brief;
  if (!audience && !success) return <Asked />;
  return (
    <Popover
      trigger={
        <TextButton className={styles.title}>
          <Asked />
        </TextButton>
      }
      title="What it is for"
      hideTitle
    >
      <dl className={styles.purpose}>
        {audience && (
          <div>
            <dt>For</dt>
            <dd>{audience}</dd>
          </div>
        )}
        {success && (
          <div>
            <dt>Good enough when</dt>
            <dd>{success}</dd>
          </div>
        )}
      </dl>
    </Popover>
  );
}

/** Before Dobby has read the request, and for a direct question, there are no numbered lines, only the words as they came. */
function AsAsked() {
  const { job } = useProof();
  return (
    <>
      <div className={styles.asked}>
        <p className="ink" dir="auto">
          {job.request}
        </p>
      </div>
      {unreadOf(job).length > 0 && (
        <ul className={styles.clauses} aria-label="Said since">
          <Unread />
        </ul>
      )}
    </>
  );
}

function moveBetween(event: React.KeyboardEvent, list: HTMLElement | null): void {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step || !list || !(event.target instanceof HTMLElement) || !event.target.matches("[data-pick]")) return;
  const picks = [...list.querySelectorAll<HTMLElement>("[data-pick]")];
  const next = picks[picks.indexOf(event.target) + step];
  if (!next) return;
  event.preventDefault();
  next.focus();
  next.click();
}
