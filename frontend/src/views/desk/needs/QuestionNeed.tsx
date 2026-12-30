import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import { useAnswerQuestion } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { TextArea } from "@/components/Field";
import { Problem } from "@/components/Said";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/**
 * A question of fact. Its answers are equal buttons: a filled one would tell the person what
 * Dobby would like to hear.
 */
export function QuestionNeed({ item, onSettled }: NeedProps) {
  const { question } = item;
  const answer = useAnswerQuestion(item.job_id ?? "");
  const [writing, setWriting] = useState(question?.options.length === 0 && question.assumption === "");
  const [text, setText] = useState("");
  if (!question) return null;
  const options = question.options.length > 0 ? question.options : question.assumption ? ["That is right"] : [];

  const send = (words: string) =>
    afterwards(answer.mutateAsync({ questionId: question.id, answer: words }), () => onSettled(`You answered: ${words}`));

  return (
    <>
      {question.assumption && <p className="pencil">{`Dobby assumed: ${question.assumption}`}</p>}
      {question.why && <p>{question.why}</p>}
      <div className={styles.acts}>
        {options.map((option) => (
          <Button key={option} busy={answer.isPending} onClick={() => send(option)}>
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
            if (text.trim()) send(text.trim());
          }}
        >
          {/* oxlint-disable-next-line jsx-a11y/no-autofocus -- the person just asked to write here */}
          <TextArea label="Your answer" rows={2} autoFocus={options.length > 0} value={text} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" busy={answer.isPending} disabled={text.trim() === ""}>
            Send this answer
          </Button>
        </form>
      )}
      {answer.error && <Problem error={answer.error} />}
    </>
  );
}
