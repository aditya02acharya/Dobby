import type { CommandKind } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useGiveVerdict } from "@/api/jobs";
import { Button, ButtonLink, TextButton } from "@/components/Button";
import { TextArea } from "@/components/Field";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { useDraft } from "@/lib/useDraft";
import { useState } from "react";
import { useProof } from "../proof";
import styles from "./Limits.module.css";

/**
 * Pause, Stop and Finish while it works. Afterwards, whether it was right. Always on the page.
 * `again` is false where the page has its own way to start from this job.
 */
export function Verbs({ again = true }: { again?: boolean }) {
  const { job, ended, mayAct } = useProof();
  if (!mayAct) return null;
  if (!ended) return <Controls />;
  // Nobody can say whether work that was never finished is right.
  return job.status === "cancelled" ? again && <Again /> : <Verdict again={again} />;
}

function useControl(kind: CommandKind) {
  const { job } = useProof();
  const send = useSendCommand(job.id);
  const waiting = job.commands.some((command) => command.kind === kind && command.status === "received");
  return { busy: send.isPending || waiting, waiting, error: send.error, press: (onSent?: () => void) => send.mutate({ kind, timing: "now" }, onSent && { onSuccess: onSent }) };
}

function Controls() {
  const { job } = useProof();
  const pause = useControl("pause");
  const resume = useControl("resume");
  const paused = job.status === "paused";
  const error = pause.error ?? resume.error;
  return (
    <div className={styles.verbs}>
      {paused ? (
        <Button look="ink" busy={resume.busy} onClick={() => resume.press()}>
          Go on
        </Button>
      ) : (
        <Button busy={pause.busy} onClick={() => pause.press()}>
          {pause.waiting ? "Pausing" : "Pause"}
        </Button>
      )}
      <StopButton />
      {error && <Problem error={error} />}
    </div>
  );
}

function StopButton() {
  const stop = useControl("cancel");
  return (
    <Popover trigger={<Button>{stop.waiting ? "Stopping" : "Stop"}</Button>} title="Stop this job?" align="end">
      {(close) => (
        <>
          <p>What is written stays here, unfinished. What was spent stays spent.</p>
          <p className="quiet">To get the best of what exists, let it finish with what it has instead.</p>
          <div className={styles.verbs}>
            <Button busy={stop.busy} onClick={() => stop.press(close)}>
              Stop this job
            </Button>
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

/** The person's judgement, which outranks every check. */
function Verdict({ again }: { again: boolean }) {
  const { job } = useProof();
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
        {again && <Again />}
      </div>
    );
  }
  const say = (correct: boolean, note = "", onSaid?: () => void) =>
    verdict.mutate(
      { correct, note },
      {
        onSuccess: () => {
          onSaid?.();
          setAsking(false);
        },
      },
    );
  return (
    <div className={styles.verdict}>
      <p>Was this right?</p>
      <Button busy={verdict.isPending} onClick={() => say(true)}>
        Yes
      </Button>
      <Popover trigger={<Button>No</Button>} title="What was wrong?" align="end">
        <Wrong busy={verdict.isPending} error={verdict.error} onSay={(note, onSaid) => say(false, note, onSaid)} />
      </Popover>
      {given && <TextButton onClick={() => setAsking(false)}>Leave it as it was</TextButton>}
      {verdict.error && verdict.variables?.correct && <Problem error={verdict.error} />}
    </div>
  );
}

function Again() {
  const { job } = useProof();
  return (
    <ButtonLink to="/new" search={{ from: job.id }}>
      Start another like it
    </ButtonLink>
  );
}

function Wrong({ busy, error, onSay }: { busy: boolean; error: Error | null; onSay: (note: string, onSaid: () => void) => void }) {
  const { job } = useProof();
  const [note, setNote, clear] = useDraft(`wrong ${job.id}`);
  return (
    <form
      className={styles.wrong}
      onSubmit={(event) => {
        event.preventDefault();
        onSay(note.trim(), clear);
      }}
    >
      <TextArea
        label={<span className="visually-hidden">What was wrong</span>}
        placeholder="Leave empty if you would rather not say"
        value={note}
        readOnly={busy}
        onChange={(event) => setNote(event.target.value)}
      />
      <p className="quiet small">Dobby learns from this. It does not reopen the job: ask for a revision to have it put right.</p>
      {error && <Problem error={error} />}
      <Button type="submit" busy={busy}>
        This was wrong
      </Button>
    </form>
  );
}
