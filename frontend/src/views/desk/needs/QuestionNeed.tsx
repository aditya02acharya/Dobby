import { afterwards } from "@/api/afterwards";
import type { Ask as Asked, AskAnswer, Question } from "@/api/contract";
import { useAnswerQuestion, useJob } from "@/api/jobs";
import { goesOn, phrase } from "@/lib/words";
import { Ask, clearAnswer } from "@/views/job/digest/Ask";
import { plainAnswer } from "@/views/job/digest/answers";
import { Finish } from "./Finish";
import type { NeedProps } from "./Needs";

const plain = (words: string): string => ` ${phrase(words).toLowerCase().replaceAll(/[^\p{L}\p{N}’']+/gu, " ").trim()} `;

/**
 * The one option that says no more than the assumption: "The last ten years" beside "Covers the last
 * ten years". When the assumption holds several of them, it is a choice of its own.
 */
function repeated(options: readonly string[], assumption: string): string | undefined {
  const assumed = plain(assumption);
  const held = options.filter((option) => plain(option).trim() !== "" && assumed.includes(plain(option)));
  const [only] = held;
  if (held.length !== 1 || only === undefined) return undefined;
  return / (no|not|never|without|except|\w+n[’']t) /.test(assumed.replace(plain(only), " ")) ? undefined : only;
}

/**
 * What Dobby goes on with meanwhile is the first of the answers, and is its choice. With nothing beside
 * it to choose from it would look like a note, so then the answer is a yes to it.
 */
export function askOf({ id, why, assumption, options }: Question): Pick<Asked, "id" | "look_for" | "answers"> & { assumes: boolean } {
  const same = repeated(options, assumption);
  const others = options.filter((option) => option !== same).map((option) => plainAnswer(phrase(option)));
  const assumed = assumption && (others.length > 0 ? plainAnswer(phrase(assumption)) : plainAnswer("That is right", phrase(assumption)));
  return {
    id,
    look_for: why,
    assumes: assumption !== "",
    answers: assumed ? [assumed, ...others] : others,
  };
}

/** A question of an agent that is still at work. */
export function QuestionNeed({ item, onSettled }: NeedProps) {
  const { question } = item;
  const send = useAnswerQuestion(item.job_id ?? "");
  const job = useJob(item.job_id ?? "").data;
  if (!question) return null;
  const { id, assumption, options } = question;
  const ask = askOf(question);
  // It waits for this at its end, and until then nothing else on the page says so.
  if (!assumption && job && goesOn(job)) ask.look_for = `${ask.look_for} Dobby cannot finish without this.`.trim();

  const onAnswer = ({ answer, words, materials, ...later }: AskAnswer) => {
    // The words as they were asked, because an answer that repeats the assumption confirms it.
    const label = answer === 0 && assumption ? phrase(assumption) : typeof answer === "number" ? ask.answers[answer]?.label : undefined;
    const said = [assumption, ...options].find((each) => phrase(each) === label) ?? words ?? "";
    afterwards(send.mutateAsync({ questionId: id, answer: said, ...later, ...(materials && materials.length > 0 && { materials }) }), () => {
      clearAnswer(id);
      onSettled(`You answered: ${said}`);
    });
  };
  return (
    <Ask
      ask={ask}
      busy={send.isPending}
      error={send.error}
      repeats={Boolean(job?.standing_id)}
      onAnswer={onAnswer}
      under={
        !assumption && <Finish job={item.job_id ?? ""} words="Finish and leave this open" disabled={send.isPending} onSettled={onSettled} />
      }
    />
  );
}
