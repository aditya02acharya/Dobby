import { afterwards } from "@/api/afterwards";
import { useSendCommand } from "@/api/commands";
import type { Ask as Asked, AskAnswer, Question } from "@/api/contract";
import { useAnswerQuestion, useJob } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { phrase } from "@/lib/words";
import { Ask, clearAnswer } from "@/views/job/digest/Ask";
import { plainAnswer } from "@/views/job/digest/answers";
import type { NeedProps } from "./Needs";

/** What Dobby goes on with meanwhile is the first of the answers, and is its choice. */
export function askOf({ id, why, assumption, options }: Question): Pick<Asked, "id" | "look_for" | "answers"> {
  return {
    id,
    look_for: why,
    answers: [...(assumption ? [{ ...plainAnswer(phrase(assumption)), reason: "it goes on with this until you answer." }] : []), ...options.filter((option) => phrase(option) !== phrase(assumption)).map((option) => plainAnswer(phrase(option)))],
  };
}

/** A question of an agent that is still at work. */
export function QuestionNeed({ item, onSettled }: NeedProps) {
  const { question } = item;
  const send = useAnswerQuestion(item.job_id ?? "");
  const finish = useSendCommand(item.job_id ?? "");
  const job = useJob(item.job_id ?? "").data;
  if (!question) return null;
  const { id, assumption, options } = question;
  const ask = askOf(question);

  const onAnswer = ({ answer, words, materials, ...later }: AskAnswer) => {
    // The words as they were asked, because an answer that repeats the assumption confirms it.
    const label = typeof answer === "number" ? ask.answers[answer]?.label : undefined;
    const said = [assumption, ...options].find((each) => phrase(each) === label) ?? words ?? "";
    afterwards(send.mutateAsync({ questionId: id, answer: said, ...later, ...(materials && materials.length > 0 && { materials }) }), () => {
      clearAnswer(id);
      onSettled(`You answered: ${said}`);
    });
  };
  return (
    <Ask
      ask={ask}
      busy={send.isPending || finish.isPending}
      error={send.error ?? finish.error}
      repeats={Boolean(job?.standing_id)}
      onAnswer={onAnswer}
      under={
        !assumption && (
          <TextButton
            disabled={send.isPending || finish.isPending}
            onClick={() => afterwards(finish.mutateAsync({ kind: "finish", text: "" }), () => onSettled("It finishes with what it has, and says what is missing."))}
          >
            Finish with what it has
          </TextButton>
        )
      }
    />
  );
}
