import { useState } from "react";
import type { Action, Question } from "@/api/contract";
import { useAnswerQuestion, useResolveAction } from "@/api/jobs";
import { Button, ButtonLink, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { Hatching } from "@/components/Gauge";
import { Problem, Said } from "@/components/Said";
import { askWords, phrase } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

/** What only the person can settle, above everything else in the brief. */
export function Pinned() {
  const { job, ended } = useProof();
  const questions = job.questions.filter((question) => question.answer === null && question.asked);
  const undecided = job.actions.filter((action) => action.status === "proposed" || action.status === "unknown");
  if (ended && undecided.length === 0) return null;
  if (questions.length + undecided.length === 0) return null;
  return (
    <div id="pinned" className={styles.pinned}>
      {undecided.map((action) =>
        action.status === "unknown" ? <Uncertain key={action.id} action={action} /> : <ToApprove key={action.id} action={action} />,
      )}
      {!ended && questions.map((question) => <Asked key={question.id} question={question} />)}
    </div>
  );
}

function OnHold() {
  return (
    <p className={styles.hold}>
      <Hatching /> Work waits for this
    </p>
  );
}

function Asked({ question }: { question: Question }) {
  const { job, mayAct } = useProof();
  const answer = useAnswerQuestion(job.id);
  const [own, setOwn] = useState<string | null>(question.options.length === 0 ? "" : null);
  const give = (words: string) => answer.mutate({ questionId: question.id, answer: words });
  return (
    <section className={styles.question} aria-label={question.text}>
      {!question.assumption && <OnHold />}
      <h3>{question.text}</h3>
      {question.assumption && (
        <p>
          Until you answer, Dobby works with <em className={styles.assumption}>{phrase(question.assumption)}</em>.
        </p>
      )}
      {question.why && <p className="quiet">{question.why}</p>}
      {mayAct && (
        <>
          {question.options.length > 0 && (
            <div className={styles.answers}>
              {question.options.map((option) => (
                <Button key={option} size="lesser" busy={answer.isPending} onClick={() => give(option)}>
                  {option}
                </Button>
              ))}
            </div>
          )}
          {own === null ? (
            <TextButton onClick={() => setOwn("")}>Answer in your own words</TextButton>
          ) : (
            <form
              className={styles.edit}
              onSubmit={(event) => {
                event.preventDefault();
                if (own.trim()) give(own.trim());
              }}
            >
              <TextField label="Your answer" value={own} onChange={(event) => setOwn(event.target.value)} />
              <Button type="submit" size="lesser" busy={answer.isPending} disabled={!own.trim()}>
                Answer
              </Button>
            </form>
          )}
        </>
      )}
      {answer.error && <Problem error={answer.error} />}
      {answer.isPending && <Said>Sending</Said>}
    </section>
  );
}

/** "To Voltaro, outside your organisation." A title that names the destination has said the first half. */
function whereTo({ title, destination, destination_note: note }: Action): string {
  const known = destination !== "" && title.includes(destination);
  const to = known ? "" : `To ${destination || "a destination that is not named"}`;
  const words = [to, note].filter(Boolean).join(", ");
  return words && `${words.replace(/^[a-z]/, (first) => first.toUpperCase())}.`;
}

function ToApprove({ action }: { action: Action }) {
  const { job } = useProof();
  return (
    <section className={styles.question} aria-label={action.title}>
      <OnHold />
      <h3>{askWords(action)}</h3>
      <p>
        {whereTo(action)} Nothing leaves before you decide.
      </p>
      <ButtonLink look="ink" size="lesser" to="/jobs/$id/approve/$actionId" params={{ id: job.id, actionId: action.id }}>
        Read it and decide
      </ButtonLink>
    </section>
  );
}

/** Nobody knows whether it happened, so it is asked and never repeated by itself. */
function Uncertain({ action }: { action: Action }) {
  const { job, mayAct } = useProof();
  const resolve = useResolveAction(job.id);
  const say = (happened: boolean) => resolve.mutate({ actionId: action.id, happened });
  return (
    <section className={styles.question} aria-label={`Did it arrive? ${action.title}`}>
      <OnHold />
      <h3>Did it arrive? It may or may not have gone.</h3>
      <p>{action.title.includes(action.destination) ? `${action.title}.` : `${action.title}, to ${action.destination}.`}</p>
      {action.receipt && <p className="quiet">{action.receipt}</p>}
      {mayAct && (
        <div className={styles.answers}>
          <Button size="lesser" busy={resolve.isPending} onClick={() => say(true)}>
            Yes, it arrived
          </Button>
          <Button size="lesser" busy={resolve.isPending} onClick={() => say(false)}>
            No, it did not
          </Button>
        </div>
      )}
      {resolve.error && <Problem error={resolve.error} />}
    </section>
  );
}
