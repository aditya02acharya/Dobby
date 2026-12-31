import type { ReactNode } from "react";
import { useState } from "react";
import type { Ask as Question, AskAnswer } from "@/api/contract";
import { Button, TextButton } from "@/components/Button";
import { Tick } from "@/components/Field";
import { Copyable } from "@/components/Copyable";
import { asMaterials, handTo, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { Problem } from "@/components/Said";
import { forgetDraft, useDraft } from "@/lib/useDraft";
import { list } from "@/lib/words";
import styles from "./Digest.module.css";

/** Names the words of an answer and the list of what is handed over with it. */
const answerPlace = (ask: string) => `answer ${ask}`;

/** Once it has arrived. */
export function clearAnswer(ask: string): void {
  handTo(answerPlace(ask)).clear();
  forgetDraft(answerPlace(ask));
}

export interface AskProps {
  /** `assumes`: the first answer is what Dobby goes by without one. */
  ask: Pick<Question, "id"> & Partial<Question> & { assumes?: boolean };
  /** Names of those who may answer, when the reader may not. */
  waitsFor?: readonly string[] | null;
  busy?: boolean;
  error?: Error | null;
  /** The job is one run of many, so an answer can count for the next ones too. */
  repeats?: boolean;
  /** Leave it out where only the ready answers will do. */
  ownWords?: boolean;
  onAnswer: (answer: AskAnswer) => void;
  /** The number of the answer that somebody points at. */
  onPoint?: (answer: number | null) => void;
  /** What else can be done about it, in one line under the answers. */
  under?: ReactNode;
}

/** The answers to one question, with whatever somebody needs in hand to choose. Its words stand above this. */
export function Ask({ ask, waitsFor = null, busy = false, error = null, repeats = false, ownWords = true, onAnswer, onPoint, under }: AskProps) {
  const { look_for: look, run, answers = [], only_they_have_it: isTheirs = false, assumes = false } = ask;
  /** The field is open: for an answer of one's own, or for one that has to be written. */
  const [writing, setWriting] = useState<{ answer: number | null } | null>(isTheirs || (answers.length === 0 && ownWords) ? { answer: null } : null);
  const [forLater, setForLater] = useState(true);
  const send = (answer: AskAnswer) => onAnswer({ ...answer, ...(repeats && { for_later_runs: forLater }) });
  const hands = answers.findIndex(({ act }) => act === "hand_over");
  const mayAnswer = waitsFor === null;
  const press = (answer: number) => (answers[answer]!.act === "hand_over" ? setWriting({ answer }) : send({ answer }));
  return (
    <>
      {look && (
        <p className={styles.look} dir="auto">
          {look}
        </p>
      )}
      {run && <Copyable label="Run this" text={run} />}
      {answers.length > 0 && (
        <ul className={styles.answers} aria-label="Answers">
          {answers.map((answer, index) => {
            const words = <Words answer={answer} isAssumed={assumes && index === 0} />;
            const isShort = !answer.follows && !answer.says;
            return (
              // oxlint-disable-next-line react/no-array-index-key -- an answer is its number
              <li key={index}>
                {mayAnswer ? (
                  <button
                    type="button"
                    data-short={isShort || undefined}
                    aria-disabled={busy || undefined}
                    aria-expanded={index === hands ? writing?.answer === index : undefined}
                    onClick={() => !busy && press(index)}
                    onFocus={() => onPoint?.(index)}
                    onBlur={() => onPoint?.(null)}
                    onPointerEnter={() => onPoint?.(index)}
                    onPointerLeave={() => onPoint?.(null)}
                  >
                    {words}
                  </button>
                ) : (
                  <p data-short={isShort || undefined}>{words}</p>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {mayAnswer && writing && (
        <OwnWords
          key={writing.answer}
          place={answerPlace(ask.id)}
          busy={busy}
          takesFocus={!isTheirs && answers.length > 0}
          onSend={(words, materials) => send({ answer: writing.answer ?? (isTheirs && hands >= 0 ? hands : null), words, materials })}
        />
      )}
      {mayAnswer && repeats && <Tick label="Also for later runs" checked={forLater} onChange={(event) => setForLater(event.target.checked)} />}
      {(under || !mayAnswer || (mayAnswer && ownWords && !writing && hands < 0)) && (
        <div className={styles.under}>
          {!mayAnswer && <strong>{`Waits for ${waitsFor.length > 0 ? list(waitsFor, "or") : "somebody who may decide"}.`}</strong>}
          {mayAnswer && ownWords && !writing && hands < 0 && <TextButton onClick={() => setWriting({ answer: null })}>Another answer</TextButton>}
          {under}
        </div>
      )}
      {error && <Problem error={error} />}
    </>
  );
}

/** What it is, what the work would say, and why Dobby would choose it. Only code's own words are in English. */
function Words({ answer: { label, follows, says, reason }, isAssumed }: { answer: Question["answers"][number]; isAssumed: boolean }) {
  const why = (reason || isAssumed) && (
    <span className={styles.reason}>
      {isAssumed ? (
        "Dobby assumed this"
      ) : (
        <>
          Dobby’s advice: <bdi>{reason}</bdi>
        </>
      )}
    </span>
  );
  return (
    <>
      <bdi className={styles.label}>{label}</bdi>
      {says || follows ? (
        <span className={styles.follows}>
          {says ? (
            <>
              It will say:{" "}
              <bdi className={styles.says}>“{says}”</bdi>
            </>
          ) : (
            <bdi>{follows}</bdi>
          )}
          {why}
        </span>
      ) : (
        why
      )}
    </>
  );
}

function OwnWords({ place, busy, takesFocus, onSend }: { place: string; busy: boolean; takesFocus: boolean; onSend: (words: string, materials: AskAnswer["materials"]) => void }) {
  const { items, hand } = useHanding(place);
  const [words, setWords] = useDraft(place);
  const [waiting, setWaiting] = useState(false);
  const [lost, setLost] = useState<string | null>(null);
  const isReady = words.trim() !== "" || items.length > 0;
  const send = async () => {
    setWaiting(true);
    await hand.arrived();
    setWaiting(false);
    const handed = itemsAt(place);
    const problem = missing(handed);
    setLost(problem);
    if (!problem) onSend(words.trim(), asMaterials(handed, words));
  };
  return (
    <form
      className={styles.own}
      onSubmit={(event) => {
        event.preventDefault();
        if (isReady && !busy && !waiting) void send();
      }}
    >
      <HandingField
        label="Your answer"
        rows={2}
        place={place}
        value={words}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here
        autoFocus={takesFocus}
        onChange={setWords}
      />
      <Button type="submit" busy={busy || waiting} disabled={!isReady}>
        Send this answer
      </Button>
      {lost !== null && <Problem error={new Error(lost)} />}
    </form>
  );
}
