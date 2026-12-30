import type { Evidence, Source } from "@/api/contract";
import { fileUrl } from "@/api/files";
import { useModels } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { RegistrationMark } from "@/components/RegistrationMark";
import { locatedWords, supportWords } from "@/lib/evidence";
import { judgeWords } from "@/lib/judges";
import { day } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { hostOf } from "@/lib/sites";
import { useProof } from "../proof";
import styles from "./Evidence.module.css";

const kindWords: Record<Source["kind"], string> = {
  web: "Web page",
  file: "Your file",
  tool: "Result of a tool",
  person: "Your words",
};

/** "Pennard Networks, 18 December 2026. Your file, page 2" */
export function sourceWords(source: Source, locator: string, now: number): string {
  const who = [source.author || source.publisher, source.published_at && day(source.published_at, now)].filter(Boolean).join(", ");
  const place = [source.version, locator].filter(Boolean).join(", ");
  const where = place ? `${kindWords[source.kind]}, ${place.replace(/^(Page|Sheet|Section|Clause|Table|Row|Line)\b/, (word) => word.toLowerCase())}` : kindWords[source.kind];
  return who ? `${who}. ${where}` : where;
}

/** A heading and the text under it stay on lines of their own, without the gaps between them. */
const lines = (text: string): string => text.replaceAll(/[^\S\n]*\n\s*/g, "\n");

/** One passage behind a claim: where it is, its words in their context, and the two questions about it. */
export function PassageView({ passage, titled }: { passage: Evidence; titled: boolean }) {
  const { job, go } = useProof();
  const models = useModels().data;
  const now = useNow();
  const source = job.sources.find((each) => each.id === passage.source_id);
  const missing = passage.located === "not_found";
  return (
    <div className={styles.passage}>
      {titled && (
        <p className={styles.sourceTitle}>
          <span>{source?.title ?? "A source that is no longer here"}</span>
          <RegistrationMark passage={passage} />
        </p>
      )}
      {source && (
        <p className="quiet">
          {sourceWords(source, passage.locator, now)}
          {source.private && ". Private"}
        </p>
      )}
      <blockquote className={styles.quote}>
        {passage.before && <span>{lines(passage.before)}</span>}
        <mark data-missing={missing || undefined}>{lines(passage.quote)}</mark>
        {passage.after && <span>{lines(passage.after)}</span>}
      </blockquote>
      <dl className={styles.verdicts}>
        <div>
          <dt>Located</dt>
          <dd>{locatedWords[passage.located]}</dd>
        </div>
        <div>
          <dt>Supports the claim</dt>
          <dd>{supportWords[passage.support]}</dd>
        </div>
      </dl>
      {passage.support_note && <p>{passage.support_note}</p>}
      {passage.warnings.length > 0 && (
        <ul>
          {passage.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
      {passage.reviewer && passage.support !== "not_judged" && <p className="quiet">{judgeWords(passage, models)}</p>}
      {source && (
        <p className={styles.verbs}>
          <TextButton onClick={() => go({ source: source.id })}>{passage.locator ? "Read it in its place" : "Read the source"}</TextButton>
          <OriginalLink source={source} />
        </p>
      )}
    </div>
  );
}

export function OriginalLink({ source }: { source: Source }) {
  const host = source.url && /^https?:/i.test(source.url) ? hostOf(source.url) : "";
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
