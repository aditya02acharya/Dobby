import { useRef, useState } from "react";
import { TextButton } from "@/components/Button";
import { Panel } from "@/components/Panel";
import { Popover } from "@/components/Popover";
import { useProof } from "../proof";
import { AskedThen } from "../rounds/Earlier";
import { Rounds } from "../rounds/Rounds";
import styles from "./Brief.module.css";
import { ClauseItem, TakenOut } from "./ClauseItem";
import { MaterialPart, NotRead, WaysOfWorking } from "./MaterialPart";

/** The left margin: what was agreed, and what was handed over. */
export function Brief() {
  const { job, search, open, earlier } = useProof();
  const list = useRef<HTMLOListElement>(null);
  /** Lines taken out on this visit, so that a slip can be undone where it happened. */
  const [takenOut, setTakenOut] = useState<ReadonlySet<string>>(new Set());
  const lines = job.brief.clauses.filter((clause) => clause.active || takenOut.has(clause.id));

  return (
    <Panel title={<Title />} open={search.panel === "brief"} onClose={() => open(undefined)} className={styles.brief}>
      <AskedThen />
      <NotRead />
      {lines.length === 0 ? (
        <AsAsked />
      ) : (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- its buttons take the keys
        <ol ref={list} className={styles.clauses} aria-label="Lines of the brief" onKeyDown={(event) => moveBetween(event, list.current)}>
          {lines.map((clause) =>
            clause.active ? (
              <ClauseItem key={clause.id} clause={clause} onTakenOut={() => setTakenOut((now) => new Set(now).add(clause.id))} />
            ) : (
              <TakenOut key={clause.id} clause={clause} />
            ),
          )}
        </ol>
      )}
      <MaterialPart />
      <WaysOfWorking />
      {!earlier && <Rounds />}
    </Panel>
  );
}

/** Whom it is for and when it is good enough, for whoever asks. */
function Title() {
  const { audience, success } = useProof().job.brief;
  if (!audience && !success) return "Brief";
  return (
    <Popover trigger={<TextButton className={styles.title}>Brief</TextButton>} title="What it is for" hideTitle>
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

/** Before Dobby has read the request there are no numbered lines, only the words as they came. */
function AsAsked() {
  const { job, ended } = useProof();
  return (
    <div className={styles.asked}>
      <p className="ink">{job.request}</p>
      {!ended && job.mode !== "direct" && <p className="quiet small">Dobby turns this into numbered lines before it starts.</p>}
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
