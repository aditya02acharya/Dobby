import type { StandingWork } from "@/api/contract";
import { useForgetAnswer } from "@/api/standing";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import styles from "./WorkSheet.module.css";

/** Answers that somebody wanted to hold for later runs. Without one, the next run asks again. */
export function Answers({ work, mayChange }: { work: StandingWork; mayChange: boolean }) {
  const forget = useForgetAnswer();
  if (work.answers.length === 0) return null;
  return (
    <section className={styles.term} aria-labelledby="answers-title">
      <h3 id="answers-title">Answers that hold for every run</h3>
      <ol className={styles.answers}>
        {work.answers.map(({ question, answer, by, at }, index) => (
          <li key={`${question} ${at}`}>
            <p>
              {question} <strong className="ink">{answer}</strong>
            </p>
            <p className="quiet small">
              {by}, <When at={at} as="day" />{" "}
              {mayChange && (
                <TextButton aria-label={`Take out the answer to “${question}”`} onClick={() => !forget.isPending && forget.mutate({ id: work.id, number: index + 1 })}>
                  Take out
                </TextButton>
              )}
            </p>
          </li>
        ))}
      </ol>
      {forget.error && <Problem error={forget.error} />}
    </section>
  );
}
