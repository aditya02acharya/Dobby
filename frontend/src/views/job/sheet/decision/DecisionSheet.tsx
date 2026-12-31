import { useId } from "react";
import { choiceWorkbook, useSetImportance } from "@/api/choices";
import { useSendCommand } from "@/api/commands";
import type { Choice, ChoiceCriterion, Importance } from "@/api/contract";
import { BlankChoice } from "@/components/Blank";
import { Button } from "@/components/Button";
import { DownloadLink } from "@/components/DownloadLink";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { capitalised } from "./words";
import { useProof } from "../../proof";
import styles from "./Decision.module.css";
import { Options } from "./Options";

const LEVELS: readonly { value: Importance; label: string }[] = [
  { value: "none", label: "not at all" },
  { value: "little", label: "a little" },
  { value: "some", label: "some" },
  { value: "much", label: "a lot" },
  { value: "most", label: "most" },
];

const isAssumed = (criterion: ChoiceCriterion) => !criterion.said && !criterion.set_by;

/** What comes first and why, what counts for it, and the options. A person changes what counts here. */
export function DecisionSheet({ choice }: { choice: Choice }) {
  const { job, earlier } = useProof();
  const title = useId();
  return (
    <Sheet className={styles.sheet} role="region" aria-labelledby={title}>
      <h2 id={title}>{choice.question}</h2>
      <div className={styles.result} role="status">
        <p className={styles.first}>{choice.result}</p>
        {[choice.because, choice.would_change, choice.instead].filter(Boolean).map((sentence) => (
          <p key={sentence}>{sentence}</p>
        ))}
      </div>
      {choice.text_says && <NotInLine key={job.round} choice={choice} />}
      {!choice.of_people && <WhatCounts choice={choice} />}
      <Options choice={choice} />
      {!earlier && (
        <p className={styles.save}>
          <DownloadLink href={choiceWorkbook(job.id, choice.id)}>As a workbook with formulas</DownloadLink>
        </p>
      )}
    </Sheet>
  );
}

/** While the job runs, Dobby has heard of the change and writes the text again by itself. */
function NotInLine({ choice }: { choice: Choice }) {
  const { job, mayAct, ended } = useProof();
  const send = useSendCommand(job.id);
  return (
    <div className={styles.notInLine}>
      <p>{choice.text_says}</p>
      {ended && mayAct && (
        <Button
          size="lesser"
          busy={send.isPending || send.isSuccess}
          onClick={() => send.mutate({ kind: "revise", text: "Bring the text in line with the choice as it stands now.", timing: "after_step" })}
        >
          Bring the text in line
        </Button>
      )}
      {send.error && <Problem error={send.error} />}
    </div>
  );
}

function WhatCounts({ choice }: { choice: Choice }) {
  const { job, mayAct } = useProof();
  const set = useSetImportance(job.id, choice.id);
  const wanted = set.isPending ? set.variables : null;
  return (
    <section className={styles.counts}>
      <h3>What counts for you</h3>
      <ul>
        {choice.criteria.map((criterion) => (
          <li key={criterion.name}>
            {`${capitalised(criterion.name)} counts `}
            <BlankChoice
              label={`How much ${criterion.name} counts${isAssumed(criterion) ? ", assumed by Dobby" : ""}`}
              set={!isAssumed(criterion)}
              guessed={isAssumed(criterion)}
              value={wanted?.criterion === criterion.name ? wanted.importance : criterion.importance}
              options={LEVELS}
              disabled={!mayAct}
              onChange={(importance) => set.mutate({ criterion: criterion.name, importance })}
            />
            {criterion.limit && <span className="quiet">{`, ${criterion.limit}`}</span>}
          </li>
        ))}
      </ul>
      {mayAct && choice.criteria.some(isAssumed) && <p className={styles.assumed}>Dobby assumed what is blue. Change what is not so.</p>}
      {set.error && <Problem error={set.error} />}
    </section>
  );
}
