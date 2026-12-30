import { useSearchText } from "@/lib/useSearchText";
import styles from "./ArchiveView.module.css";

/** One large line to write in. It searches as the person writes. */
export function SearchLine({ value, onChange }: { value: string; onChange: (words: string) => void }) {
  const [text, setText] = useSearchText(value, onChange);
  return (
    <input
      type="search"
      className={styles.search}
      aria-label="Search past jobs"
      placeholder="Words in the job or its result"
      value={text}
      onChange={(event) => setText(event.target.value)}
    />
  );
}
