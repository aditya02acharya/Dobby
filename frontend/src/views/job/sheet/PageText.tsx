import type { PageContent, PageItem } from "@/api/changes";
import styles from "./Pages.module.css";

/** What a page asks and what it takes as right, to be read without going through it. Folded, because whoever tries the page wants to answer first. */
export function PageText({ page: { items } }: { page: PageContent }) {
  if (items.length === 0) return null;
  return (
    <details className={styles.questions}>
      <summary>Questions and answers</summary>
      <ol>
        {items.map((item) => (
          <li key={item.id}>
            <p>{item.kind === "note" ? item.text : item.ask}</p>
            {item.answer && item.answer.length > 0 && <p className={styles.answer}>{answerWords(item)}</p>}
            {item.explain && <p className="quiet">{item.explain}</p>}
          </li>
        ))}
      </ol>
    </details>
  );
}

function answerWords({ kind, answer = [], unit, tolerance }: PageItem): string {
  if (kind !== "number") return answer.join(kind === "choice" ? ", " : " or ");
  const within = tolerance ? `, or up to ${tolerance} away from it` : "";
  return `${[answer.join(" or "), unit].filter(Boolean).join(" ")}${within}`;
}
