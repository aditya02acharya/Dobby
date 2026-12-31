import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import { useSendCommand } from "@/api/commands";
import { useAnswerQuestion, useJob } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { Tick } from "@/components/Field";
import { asMaterials, itemsAt, missing, useHanding } from "@/components/material/handing";
import { HandingField } from "@/components/material/HandingField";
import { Problem } from "@/components/Said";
import { phrase } from "@/lib/words";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/**
 * A question of fact. Its answers are equal buttons: a filled one would tell the person what
 * Dobby would like to hear. What Dobby goes on with meanwhile is the first of them.
 */
export function QuestionNeed({ item, onSettled }: NeedProps) {
  const { question } = item;
  const answer = useAnswerQuestion(item.job_id ?? "");
  const finish = useSendCommand(item.job_id ?? "");
  const repeats = Boolean(useJob(item.job_id ?? "").data?.standing_id);
  const place = `answer ${question?.id}`;
  const { hand } = useHanding(place);
  const [writing, setWriting] = useState(question?.options.length === 0 && question.assumption === "");
  const [text, setText] = useState("");
  const [forLater, setForLater] = useState(true);
  const [waiting, setWaiting] = useState(false);
  const [lost, setLost] = useState<string | null>(null);
  if (!question) return null;
  const { assumption, options } = question;
  const busy = answer.isPending || finish.isPending || waiting;

  const send = (words: string, own = false) =>
    afterwards(
      answer.mutateAsync({
        questionId: question.id,
        answer: words,
        ...(repeats && { for_later_runs: forLater }),
        ...(own && { materials: asMaterials(itemsAt(place), words) }),
      }),
      () => {
        hand.clear();
        onSettled(`You answered: ${words}`);
      },
    );
  const sendOwn = () => {
    setWaiting(true);
    void hand.arrived().then(() => {
      setWaiting(false);
      const problem = missing(itemsAt(place));
      setLost(problem);
      if (!problem) send(text.trim(), true);
    });
  };

  return (
    <>
      {(question.why || assumption) && (
        <p>
          {question.why}{" "}
          {assumption && (
            <>
              Until you answer, Dobby assumes: <span className="pencil">{phrase(assumption)}.</span>
            </>
          )}
        </p>
      )}
      <div className={styles.acts}>
        {assumption && (
          <Button busy={busy} onClick={() => send(assumption)}>
            {phrase(assumption)}
          </Button>
        )}
        {options.filter((option) => phrase(option) !== phrase(assumption)).map((option) => (
          <Button key={option} busy={busy} onClick={() => send(option)}>
            {option}
          </Button>
        ))}
        {!writing && <TextButton onClick={() => setWriting(true)}>Answer in your own words</TextButton>}
      </div>
      {writing && (
        <form
          className={styles.own}
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim() && !busy) sendOwn();
          }}
        >
          <HandingField
            label="Your answer"
            rows={2}
            place={place}
            // oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here
            autoFocus={options.length > 0 || assumption !== ""}
            value={text}
            onChange={setText}
          />
          <Button type="submit" busy={busy} disabled={text.trim() === ""}>
            Send this answer
          </Button>
        </form>
      )}
      {repeats && <Tick label="Also for later runs" checked={forLater} onChange={(event) => setForLater(event.target.checked)} />}
      {/* No answer to the question, so it does not stand among them */}
      {!assumption && (
        <p className={styles.instead}>
          <TextButton
            disabled={busy}
            onClick={() => afterwards(finish.mutateAsync({ kind: "finish", text: "" }), () => onSettled("It finishes with what it has, and says what is missing."))}
          >
            Finish with what it has
          </TextButton>
        </p>
      )}
      {(lost !== null || answer.error || finish.error) && <Problem error={answer.error ?? finish.error ?? new Error(lost ?? "")} />}
    </>
  );
}
