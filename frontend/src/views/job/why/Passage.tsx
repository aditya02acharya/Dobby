import type { Evidence, Source } from "@/api/contract";
import { fileUrl } from "@/api/files";
import { TextButton } from "@/components/Button";
import { passageStanding, passageWords } from "@/lib/evidence";
import { hostOf } from "@/lib/sites";
import { day } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { useProof } from "../proof";
import styles from "./Why.module.css";

const kindWords: Record<Source["kind"], string> = {
  web: "Web page",
  file: "Your file",
  tool: "Result of a tool",
  person: "Your words",
};

/** What begins a place or a version, and stands within the sentence here. */
const WITHIN = /^(?:Page|Sheet|Section|Clause|Table|Row|Line|Last|Updated)\b/;

/** "Pennard Networks, 18 December 2026. Your file, page 2" */
export function sourceWords(source: Source, locator: string, now: number): string {
  const who = [source.author || source.publisher, source.published_at && day(source.published_at, now)].filter(Boolean).join(", ");
  const places = [source.version, locator].filter(Boolean).map((each) => each.replace(WITHIN, (word) => word.toLowerCase()));
  const where = [kindWords[source.kind], ...places].join(", ");
  return who ? `${who}. ${where}` : where;
}

/** A heading and the text under it stay on lines of their own, without the gaps between them. */
const lines = (text: string): string => text.replaceAll(/[^\S\n]*\n\s*/g, "\n");

/** One passage that a statement rests on: whose words, where they are, and what is wrong with them, if anything. */
export function Passage({ passage }: { passage: Evidence }) {
  const { job, go } = useProof();
  const now = useNow();
  const source = job.sources.find((each) => each.id === passage.source_id);
  const sound = passageStanding(passage) === "sound";
  return (
    <div className={styles.passage}>
      <p>
        {source ? <TextButton onClick={() => go({ source: source.id })}>{source.title}</TextButton> : "A source that is no longer here"}
        {source && <span className="quiet small">{sourceWords(source, passage.locator, now)}</span>}
      </p>
      <blockquote className={styles.quote}>
        {passage.before && <span>{lines(passage.before)}</span>}
        <mark data-missing={passage.located === "not_found" || undefined}>{lines(passage.quote)}</mark>
        {passage.after && <span>{lines(passage.after)}</span>}
      </blockquote>
      {!sound && <p>{passage.support_note || `${passageWords(passage)}.`}</p>}
      {passage.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
    </div>
  );
}

/** Where the demonstration's invented pages are: a name inside Docker, which no browser can open. */
const DEMONSTRATION = "mock-gateway:9000";

export function OriginalLink({ source }: { source: Source }) {
  const host = source.url && /^https?:/i.test(source.url) ? hostOf(source.url) : "";
  if (host === DEMONSTRATION) return null;
  if (source.url && host) {
    return (
      <a href={source.url} target="_blank" rel="noopener noreferrer">
        {`Open ${host}`}
      </a>
    );
  }
  if (!source.file_id) return null;
  return (
    <a href={fileUrl(source.file_id)} target="_blank" rel="noopener">
      Open the file
    </a>
  );
}
