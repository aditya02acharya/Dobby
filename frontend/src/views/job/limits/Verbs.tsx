import type { CommandCreate, CommandKind } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useGiveVerdict } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { useState } from "react";
import { useDeciding } from "../digest/deciding";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

/** Pause and Stop while it works. Afterwards, whether it was right. Always on the page. */
export function Verbs() {
  const { job, ended, mayAct } = useProof();
  const { open, hasList } = useDeciding();
  if (!mayAct) return null;
  if (!ended) return <Controls />;
  // Nobody can say whether work that was never finished is right, nor before what is open is settled.
  return job.status === "cancelled" || open.length > 0 || hasList ? null : <Verdict />;
}

function useControl(kind: CommandKind) {
  const { job } = useProof();
  const send = useSendCommand(job.id);
  const waiting = job.commands.some((command) => command.kind === kind && command.status === "received");
  return { busy: send.isPending || waiting, waiting, error: send.error, press: (onSent?: () => void, more: Pick<CommandCreate, "keep"> = {}) => send.mutate({ kind, timing: "now", ...more }, onSent && { onSuccess: onSent }) };
}

function Controls() {
  const { job } = useProof();
  const pause = useControl("pause");
  return (
    <div className={styles.verbs}>
      {/* "Go on" stands beside the word that says it is paused. */}
      {job.status !== "paused" && (
        <Button busy={pause.busy} onClick={() => pause.press()}>
          {pause.waiting ? "Pausing" : "Pause"}
        </Button>
      )}
      <StopButton />
      {pause.error && <Problem error={pause.error} />}
    </div>
  );
}

/** `isFirst`: nothing has to be answered before. */
export function GoOnButton({ isFirst }: { isFirst: boolean }) {
  const resume = useControl("resume");
  return (
    <>
      <Button look={isFirst ? "ink" : "plain"} busy={resume.busy} onClick={() => resume.press()}>
        Go on
      </Button>
      {resume.error && <Problem error={resume.error} />}
    </>
  );
}

function StopButton() {
  const { job } = useProof();
  const stop = useControl("cancel");
  const before = job.rounds.findLast((round) => round.number < job.round && round.status === "done")?.number;
  return (
    <Popover trigger={<Button>{stop.waiting ? "Stopping" : "Stop"}</Button>} title="Stop this job?" align="end">
      {(close) => (
        <>
          {before === undefined ? (
            <p>What is written stays here, unfinished. What was spent stays spent.</p>
          ) : (
            <p>{`Nothing of round ${job.round} counts then, unless you keep it. What was spent stays spent.`}</p>
          )}
          <p className="quiet">To get the best of what exists, let it finish with what it has instead.</p>
          <div className={styles.verbs}>
            {before === undefined ? (
              <Button busy={stop.busy} onClick={() => stop.press(close)}>
                Stop this job
              </Button>
            ) : (
              <>
                <Button look="ink" busy={stop.busy} onClick={() => stop.press(close, { keep: "earlier" })}>
                  {`Stop, and keep the result of round ${before}`}
                </Button>
                <Button busy={stop.busy} onClick={() => stop.press(close, { keep: "now" })}>
                  Stop, and keep what there is now
                </Button>
              </>
            )}
            <FinishButton onDone={close} />
          </div>
          {stop.error && <Problem error={stop.error} />}
        </>
      )}
    </Popover>
  );
}

/** Ends the search for more: Dobby writes up and checks what exists, and lists the gaps. */
export function FinishButton({ onDone }: { onDone?: () => void }) {
  const { mayAct } = useProof();
  const finish = useControl("finish");
  if (!mayAct) return null;
  return (
    <>
      <Button busy={finish.busy} onClick={() => finish.press(onDone)}>
        {finish.waiting ? "Finishing with what it has" : "Finish with what it has"}
      </Button>
      {finish.error && <Problem error={finish.error} />}
    </>
  );
}

/**
 * The person's judgement, which outranks every check. After *No* the next thing is to say what
 * should be different, so that is where the cursor goes.
 */
function Verdict() {
  const { job, instruct } = useProof();
  const verdict = useGiveVerdict(job.id);
  const [asking, setAsking] = useState(false);
  const given = job.verdict;
  if (given && !asking) {
    return (
      <div className={styles.verdict}>
        <p>
          <span className="ink">{given.correct ? "You said this was right." : "You said this was wrong."}</span>
          {given.note && ` ${given.note}`}
        </p>
        <TextButton onClick={() => setAsking(true)}>Change that</TextButton>
      </div>
    );
  }
  const say = (correct: boolean) => {
    verdict.mutate({ correct }, { onSuccess: () => setAsking(false) });
    // At once: when the server answers, the person may be writing somewhere else already.
    if (!correct) instruct({});
  };
  return (
    <div className={styles.verdict}>
      <p>Did it do what you asked?</p>
      <Button busy={verdict.isPending} onClick={() => say(true)}>
        Yes
      </Button>
      <Button busy={verdict.isPending} onClick={() => say(false)}>
        No, change it
      </Button>
      {given && <TextButton onClick={() => setAsking(false)}>Leave it as it was</TextButton>}
      {verdict.error && <Problem error={verdict.error} />}
    </div>
  );
}
