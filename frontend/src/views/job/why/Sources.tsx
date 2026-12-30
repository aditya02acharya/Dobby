import { TextButton } from "@/components/Button";
import { useNow } from "@/lib/useNow";
import { useProof } from "../proof";
import { sourceWords } from "./Passage";
import styles from "./Why.module.css";

/** Everything the job has read, the latest first. Each opens in full. */
export function Sources() {
  const { job, go } = useProof();
  const now = useNow();
  return (
    <ul className={styles.sources}>
      {job.sources.toReversed().map((source) => (
        <li key={source.id}>
          <TextButton onClick={() => go({ source: source.id })}>{source.title}</TextButton>
          <span className="quiet small">{sourceWords(source, "", now)}</span>
        </li>
      ))}
    </ul>
  );
}
