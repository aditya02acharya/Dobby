import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useState } from "react";
import type { Action, JobDetail, Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import type { useDecideAction, useResolveAction } from "@/api/jobs";
import { Button, ButtonLink } from "@/components/Button";
import { TextArea, TextField } from "@/components/Field";
import { Problem } from "@/components/Said";
import { count, pastAfterVerb } from "@/lib/time";
import { list } from "@/lib/words";
import styles from "./Approval.module.css";
import type { Content } from "./content";
import type { Effect } from "./effect";
import type { Stage } from "./stage";
import { mayDecide, maySettle, who } from "./stage";
import { Destination } from "./Terms";

export interface DecisionProps {
  job: JobDetail;
  action: Action;
  content: Content;
  stage: Stage;
  effect: Effect;
  person: Person | null;
  changes: number;
  now: number;
  successor: Action | undefined;
  /** It was open when this page was opened, and somebody or something else settled it. */
  overtaken: boolean;
  decide: ReturnType<typeof useDecideAction>;
  resolve: ReturnType<typeof useResolveAction>;
  onApproved: () => void;
}

/** The strip along the foot: what an approval covers and the decision, or what became of it. */
export function Decision(props: DecisionProps) {
  const { stage, decide, resolve, action, now } = props;
  const lapsed = action.expires_at !== null && Date.parse(action.expires_at) <= now;
  return (
    <div className={styles.decision}>
      {stage.asks === "decision" && (lapsed ? <Lapsed action={action} now={now} /> : <Asking {...props} />)}
      {stage.asks === "settling" && <Settling {...props} />}
      <div role="status">{stage.outcome && <Outcome {...props} outcome={stage.outcome} />}</div>
      {(decide.error ?? resolve.error) && <Problem error={(decide.error ?? resolve.error)!} />}
    </div>
  );
}

function Lapsed({ action, now }: { action: Action; now: number }) {
  return (
    <div className={styles.bound}>
      <p className={styles.said}>The time to decide on this has passed.</p>
      <p>It ended {pastAfterVerb(action.expires_at!, now)}. If this is still needed, Dobby has to ask again.</p>
    </div>
  );
}

function Asking(props: DecisionProps) {
  const { job, action, content, effect, person, changes, decide, onApproved } = props;
  // Kept here, above the form, so that closing the form or a refused request does not lose the words.
  const [guidance, setGuidance] = useState("");
  const [declining, setDeclining] = useState(false);
  const send = (approve: boolean) =>
    decide.mutate(
      { actionId: action.id, approve, fingerprint: action.fingerprint, guidance: approve ? "" : guidance.trim() },
      approve ? { onSuccess: onApproved } : {},
    );

  if (!mayDecide(person, job)) {
    const others = job.approvers.length > 0 ? `${list(job.approvers, "or")}, or an owner,` : "An owner";
    return <p className={styles.bound}>{others} decides on this. You can read it, and nothing happens until then.</p>;
  }
  if (declining) {
    return (
      <form
        className={styles.declining}
        onSubmit={(event) => {
          event.preventDefault();
          if (!decide.isPending) send(false);
        }}
      >
        <TextArea
          label="What should be different?"
          hint="If you write nothing, Dobby goes on without it."
          rows={2}
          maxLength={4_000}
          value={guidance}
          onChange={(event) => setGuidance(event.target.value)}
          // oxlint-disable-next-line jsx-a11y/no-autofocus -- it replaces the button that was just pressed
          autoFocus
        />
        <div className={styles.verbs}>
          <Button onClick={() => setDeclining(false)}>Go back</Button>
          <Button type="submit" busy={decide.isPending}>
            {effect.decline}
          </Button>
        </div>
      </form>
    );
  }
  return (
    <Bound
      verbs={
        <>
          <Button onClick={() => setDeclining(true)}>{effect.decline}</Button>
          <Button look="ink" busy={decide.isPending} onClick={() => send(true)}>
            {effect.approve}
          </Button>
        </>
      }
    >
      Your approval covers {covered(content, effect)}, exactly as shown. If anything in it changes, Dobby has to ask again.{" "}
      <span className={`quiet ${styles.print}`}>Fingerprint {fingerprintWords(action.fingerprint)}</span>
      <div className={`${styles.summary} phone-only`}>
        <Destination action={action} brief />
        {changes > 0 && <strong>{count(changes, "change")} since the last version</strong>}
      </div>
    </Bound>
  );
}

function Bound({ children, verbs }: { children: ReactNode; verbs: ReactNode }) {
  return (
    <>
      <div className={styles.bound}>{children}</div>
      <div className={styles.verbs}>{verbs}</div>
    </>
  );
}

function covered(content: Content, effect: Effect): string {
  const value = (key: string) => content.fields.find((field) => field.key === key)?.value;
  if (content.kind !== "email") return `${effect.noun}, this destination and these terms`;
  const files = value("attached")?.split("\n").length ?? 0;
  const people = ["to", "cc", "bcc"].flatMap((key) => value(key)?.split(", ") ?? []).length;
  return list([
    effect.noun,
    ...(files > 0 ? [files === 1 ? "its attachment" : `its ${files} attachments`] : []),
    people === 1 ? "this address" : `these ${people} addresses`,
  ]);
}

/** Enough of it to compare with the record of the job. */
function fingerprintWords(fingerprint: string): string {
  return `${fingerprint.slice(0, 4)} ${fingerprint.slice(4, 8)}`;
}

/** An uncertain outcome is a question of fact, so both answers look the same. */
function Settling({ action, job, person, effect, resolve }: DecisionProps) {
  const [note, setNote] = useState("");
  const answer = (happened: boolean) => resolve.mutate({ actionId: action.id, happened, note: note.trim() });
  return (
    <>
      <div className={styles.bound}>
        <p className={styles.said}>{effect.question}</p>
        <p>
          {action.receipt} {action.receipt.includes("not") ? "" : "It may or may not have happened. "}Dobby does not try again
          until somebody has looked.
        </p>
      </div>
      {maySettle(person, job) ? (
        <div className={styles.settling}>
          <TextField
            label="How do you know?"
            hint="You can leave this empty"
            value={note}
            maxLength={4_000}
            onChange={(event) => setNote(event.target.value)}
          />
          <div className={styles.verbs}>
            <Button busy={resolve.isPending} onClick={() => answer(true)}>
              {effect.yes}
            </Button>
            <Button busy={resolve.isPending} onClick={() => answer(false)}>
              {effect.no}
            </Button>
          </div>
        </div>
      ) : (
        <p className={styles.bound}>{job.requested_by} or an owner has to say.</p>
      )}
    </>
  );
}

function Outcome(props: DecisionProps & { outcome: NonNullable<Stage["outcome"]> }) {
  const { action, job, stage, outcome, person, successor, overtaken } = props;
  const others = useDesk().data?.attention.filter((item) => item.action?.id !== action.id).length ?? 0;
  return (
    <div className={styles.outcome}>
      <div>
        {overtaken && <p>This changed while you were reading it.</p>}
        <p className={styles.said}>{outcome.said}</p>
        {outcome.more.map((line) => (
          <p key={line}>{line}</p>
        ))}
        {action.guidance && stage.rule === null && (
          <p>
            {who(action.decided_by, person?.name)} wrote: “{action.guidance}”
          </p>
        )}
      </div>
      <div className={styles.next}>
        {successor && (
          <ButtonLink look="ink" to="/jobs/$id/approve/$actionId" params={{ id: job.id, actionId: successor.id }}>
            Read the newer version
          </ButtonLink>
        )}
        <ButtonLink to="/jobs/$id" params={{ id: job.id }}>
          Go to the job
        </ButtonLink>
        {others > 0 && <Link to="/">{others === 1 ? "One other thing needs you" : `${others} other things need you`}</Link>}
      </div>
    </div>
  );
}

