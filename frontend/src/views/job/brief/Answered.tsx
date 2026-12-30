import { When } from "@/components/When";
import { count } from "@/lib/time";
import { useProof } from "../proof";
import styles from "./Brief.module.css";

/** What the person was asked and said, because the work rests on it. */
export function Answered() {
  const answered = useProof().job.questions.filter((question) => question.answer !== null);
  if (answered.length === 0) return null;
  return (
    <details className={`${styles.part} ${styles.more}`}>
      <summary>{`${count(answered.length, "question")} answered`}</summary>
      <dl className={styles.answered}>
        {answered.map((question) => (
          <div key={question.id}>
            <dt>{question.text}</dt>
            <dd>
              <span className="ink">{question.answer}</span>
              {question.answered_at && (
                <span className="quiet small">
                  {" "}
                  <When at={question.answered_at} />
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
