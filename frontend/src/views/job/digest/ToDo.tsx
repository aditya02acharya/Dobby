import { useState } from "react";
import type { StillToDo } from "@/api/contract";
import { afterwards } from "@/api/afterwards";
import { useStartChanges, useUndoAnswer } from "@/api/asks";
import { useRerunCheck, useWaiveCheck } from "@/api/jobs";
import { useSettings } from "@/api/setup";
import { Button, TextButton } from "@/components/Button";
import { MoneyBlank } from "@/components/LimitsSentence";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { list } from "@/lib/words";
import { useProof } from "../proof";
import { LEFT } from "../why/CheckActs";
import { decidedWords, useDeciding } from "./deciding";
import styles from "./Digest.module.css";
import { isFindable, todoKey } from "./spots";

/** So many are read at a glance, and a long one counts for more. */
const IN_VIEW = 5;
const CHARACTERS = { wide: 420, phone: 260 };

/** Everything that needs another round, whatever the reason, and the one button that starts it. */
export function ToDo() {
  const { job, mayAct, earlier } = useProof();
  const { digest, decided, isPlain } = useDeciding();
  const most = CHARACTERS[useIsPhone() ? "phone" : "wide"];
  const changes = decided.map(decidedWords).filter(Boolean);
  const entries = [
    ...changes.map((words) => (
      <li key={words} className="ink">
        <bdi>{words}</bdi>
      </li>
    )),
    ...digest.still_to_do.map((entry, at) => <Entry key={entry.id} entry={entry} at={at} />),
  ];
  const lengths = [...changes, ...digest.still_to_do.map(({ does }) => does)].map(({ length }) => length);
  const shown = lengths.filter((_, at) => at === 0 || (at < IN_VIEW && lengths.slice(0, at + 1).reduce((sum, each) => sum + each, 0) <= most)).length;
  // One more is not worth a press.
  const inView = entries.length === shown + 1 && entries.length <= IN_VIEW ? entries.length : shown;
  return (
    <>
      <ul className={styles.will}>{entries.slice(0, inView)}</ul>
      {entries.length > inView && (
        <details className={styles.more}>
          <summary>{`${entries.length - inView} more`}</summary>
          <ul className={styles.will}>{entries.slice(inView)}</ul>
        </details>
      )}
      {mayAct ? isPlain ? <GoOnInWords /> : <GoOn /> : earlier ? null : <p>{`Waits for ${job.may_answer.length > 0 ? list(job.may_answer, "or") : job.requested_by}.`}</p>}
    </>
  );
}

function Entry({ entry: { does, spots, covers, unchecked, may_leave: mayLeave }, at }: { entry: StillToDo; at: number }) {
  const { job, mayAct, go, open } = useProof();
  const { show } = useDeciding();
  const place = spots.findIndex((spot) => isFindable(job, spot));
  const leave = useWaiveCheck(job.id);
  const [check, ...also] = covers.filter((each) => each.startsWith("check:")).map((each) => each.slice("check:".length));
  return (
    <li>
      <bdi>{does}</bdi>{" "}
      <span className={styles.entryActs}>
        {/* What has a place in the work is explained there. */}
        {place >= 0 && !unchecked && (
          <TextButton aria-label={`Show where: ${does}`} onClick={() => show(todoKey(at, place), spots[place]!)}>
            Show where
          </TextButton>
        )}
        {check !== undefined && place < 0 && (
          <TextButton
            aria-label={`Why: ${does}`}
            onClick={() => {
              go({ check, claim: undefined, clause: undefined, why: undefined });
              open("evidence");
            }}
          >
            Why
          </TextButton>
        )}
        {mayAct && mayLeave && check !== undefined && (
          <TextButton aria-label={`Leave it: ${does}`} disabled={leave.isPending} onClick={() => leave.mutate({ checkId: check, reason: LEFT, also })}>
            Leave it
          </TextButton>
        )}
      </span>
      {leave.error && <Problem error={leave.error} />}
    </li>
  );
}

function GoOn() {
  const { job } = useProof();
  const { open, turnTo } = useDeciding();
  const most = useSettings().data?.organisation.max_job_usd ?? null;
  const [amount, setAmount] = useState<string | null>(null);
  const start = useStartChanges(job.id);
  const toAsk = open[0] && <TextButton onClick={() => turnTo(open[0]!.id)}>{`${count(open.length, "question")} still open`}</TextButton>;
  // Going on, and for how much, is itself the question.
  if (open.some(({ answers }) => answers.some(({ act }) => act === "go_on"))) return <div className={styles.start}>{toAsk}</div>;
  return (
    <>
      <div className={styles.start}>
        <Button look="ink" busy={start.isPending} onClick={() => start.mutate(amount === null ? {} : { limits: { budget_usd: amount } })}>
          Go on
        </Button>
        <span className="small">
          Costs at most <MoneyBlank value={amount ?? job.limits.budget_usd} set={amount !== null} ceiling={most} onChange={setAmount} />.
        </span>
        <Undo />
        {toAsk}
      </div>
      {start.error && <Problem error={start.error} />}
    </>
  );
}

function Undo() {
  const { job } = useProof();
  const { decided, turnTo } = useDeciding();
  const undo = useUndoAnswer(job.id);
  const last = decided.toSorted((one, other) => one.given!.at.localeCompare(other.given!.at)).at(-1);
  if (!last) return null;
  return (
    <>
      <TextButton disabled={undo.isPending} onClick={() => afterwards(undo.mutateAsync(last.id), () => turnTo(last.id))}>
        Undo the last answer
      </TextButton>
      {undo.error && <Problem error={undo.error} />}
    </>
  );
}

/** Without a digest the server has no round to make of this, so it goes on in words that somebody sends. */
function GoOnInWords() {
  const { job, instruct } = useProof();
  const { digest } = useDeciding();
  const rerun = useRerunCheck(job.id);
  const wrong = digest.still_to_do.filter(({ unchecked }) => !unchecked);
  const due = digest.still_to_do.find(({ unchecked }) => unchecked)?.covers[0]?.slice("check:".length);
  return (
    <div className={styles.start}>
      {wrong.length > 0 && (
        <Button look="ink" onClick={() => instruct({ words: ["Put this right:", ...wrong.map(({ does }) => `- ${does}`)].join("\n") })}>
          Go on
        </Button>
      )}
      {due !== undefined && (
        // The job goes back to its checks for any one of them, and makes all that are due.
        <Button busy={rerun.isPending} onClick={() => rerun.mutate(due)}>
          Check it again
        </Button>
      )}
      {rerun.error && <Problem error={rerun.error} />}
    </div>
  );
}
