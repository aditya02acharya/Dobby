import { useRef } from "react";
import type { Clause } from "@/api/contract";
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
  const questions = job.questions.filter((question) => question.answer === null).length;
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
          <ol ref={list} className={styles.clauses} onKeyDown={(event) => moveBetween(event, list.current)}>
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
              .filter((check) => check.status !== "passed" || search.check === check.id)
              .map((check) => (
                <CheckLine key={check.id} check={check} />
              ))}
          </ul>
          <AllOf checks={general} />
        </section>
      )}
      <Answered />
      <Conflicts />
      <Withdrawn />
      <Files />
    </Panel>
  );
}

/** Passing checks are listed only when somebody asks. Anything else is already on the page. */
function AllOf({ checks }: { checks: readonly Parameters<typeof CheckLine>[0]["check"][] }) {
  const passed = checks.filter((check) => check.status === "passed");
  if (passed.length === 0) return null;
  return (
    <details className={styles.more}>
      <summary>{passed.length === 1 ? "The one that passed" : `The ${passed.length} that passed`}</summary>
      <ul className={styles.checks}>
        {passed.map((check) => (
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
  const { job } = useProof();
  return (
    <div className={styles.asked}>
      <p className="ink">{job.request}</p>
      <p className="quiet small">Your words. Dobby turns them into numbered lines before it starts.</p>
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
