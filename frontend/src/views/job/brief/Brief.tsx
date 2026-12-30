import { useRef } from "react";
import type { Check, Clause } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Panel } from "@/components/Panel";
import { PatchStrip } from "@/components/Patches";
import { useProof } from "../proof";
import { AddLine } from "./AddLine";
import { Answered } from "./Answered";
import styles from "./Brief.module.css";
import { CheckLine } from "./CheckLine";
import { ClauseItem } from "./ClauseItem";
import { Conflicts } from "./Conflicts";
import { Files } from "./Files";
import { Pinned } from "./Pinned";
import { Withdrawn } from "./Withdrawn";

/** How many things in the brief wait for the person's word. */
export function toConfirm(clauses: readonly Clause[], openQuestions: number): number {
  return clauses.filter((clause) => clause.active && clause.origin === "assumed").length + openQuestions;
}

/** The left margin: what was agreed, how each line is checked, and what is still open. */
export function Brief() {
  const { job, search, go, open, mayAct, ended } = useProof();
  const list = useRef<HTMLOListElement>(null);
  const active = job.brief.clauses.filter((clause) => clause.active);
  const general = job.checks.filter((check) => check.clause_id === null);
  // While it works, a check that has yet to run is no news. Once it has ended, it is a gap, unless somebody stopped it.
  const missed = ended && job.status !== "cancelled";
  const quiet = (check: Check) => check.status === "passed" || (check.status === "not_run" && !missed);
  const questions = job.questions.filter((question) => question.answer === null && question.asked).length;
  const waiting = ended ? 0 : toConfirm(active, questions);

  const showFirst = () => {
    const first = active.find((clause) => clause.origin === "assumed");
    if (questions > 0 || !first) document.getElementById("pinned")?.scrollIntoView({ block: "nearest" });
    else go({ clause: first.id });
  };

  return (
    <Panel
      title="Brief"
      aside={waiting > 0 && <TextButton className={styles.toConfirm} onClick={showFirst}>{`${waiting} to confirm`}</TextButton>}
      open={search.panel === "brief"}
      onClose={() => open(undefined)}
      className={styles.brief}
    >
      <Pinned />
      {active.length === 0 ? (
        <AsAsked />
      ) : (
        <>
          {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- its buttons take the keys */}
          <ol ref={list} className={styles.clauses} aria-label="Lines of the brief" onKeyDown={(event) => moveBetween(event, list.current)}>
            {active.map((clause) => (
              <ClauseItem key={clause.id} clause={clause} />
            ))}
          </ol>
        </>
      )}
      {mayAct && !ended && active.length > 0 && <AddLine />}
      {active.length > 0 && <Purpose />}
      {general.length > 0 && (
        <section className={styles.part} aria-label="Checks on every file">
          <h3>Checks on every file</h3>
          <PatchStrip checks={general} ended={ended} />
          <ul className={styles.checks}>
            {general
              .filter((check) => !quiet(check) || search.check === check.id)
              .map((check) => (
                <CheckLine key={check.id} check={check} />
              ))}
          </ul>
          <Folded checks={general.filter(quiet).filter((check) => check.status === "not_run")} one={ended ? "The one not run" : "The one still to run"} many={(number) => `The ${number} ${ended ? "not run" : "still to run"}`} />
          <Folded checks={general.filter((check) => check.status === "passed")} one="The one that passed" many={(number) => `The ${number} that passed`} />
        </section>
      )}
      <Answered />
      <Conflicts />
      <Withdrawn />
      <Files />
    </Panel>
  );
}

/** Checks that ask for nothing are listed only when somebody opens them. */
function Folded({ checks, one, many }: { checks: readonly Check[]; one: string; many: (number: number) => string }) {
  if (checks.length === 0) return null;
  return (
    <details className={styles.more}>
      <summary>{checks.length === 1 ? one : many(checks.length)}</summary>
      <ul className={styles.checks}>
        {checks.map((check) => (
          <CheckLine key={check.id} check={check} />
        ))}
      </ul>
    </details>
  );
}

function Purpose() {
  const { audience, success } = useProof().job.brief;
  if (!audience && !success) return null;
  return (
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
  );
}

/** Before Dobby has read the request there are no numbered lines, only the words as they came. */
function AsAsked() {
  const { job, ended } = useProof();
  return (
    <div className={styles.asked}>
      <p className="ink">{job.request}</p>
      <p className="quiet small">{ended ? "Your words." : "Your words. Dobby turns them into numbered lines before it starts."}</p>
    </div>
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
