import type { Action, JobDetail } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Differences } from "@/components/Differences";
import { verbWords } from "@/lib/words";
import styles from "./Approval.module.css";
import type { Change } from "./compare";
import type { Stage } from "./stage";

export interface ChangesProps {
  title: string;
  since: string;
  changes: readonly Change[];
  onShow: (change: number) => void;
}

/** What is different from the version before, in the order of the page. Each leads to its place in the text. */
export function Changes({ title, since, changes, onShow }: ChangesProps) {
  return (
    <section className={styles.reasons} aria-labelledby="changes-title">
      <h3 id="changes-title">{title}</h3>
      <p className="quiet small">{since}</p>
      <ol className={styles.changes}>
        {changes.map((change) => (
          <li key={change.number}>
            <span className={styles.number} aria-hidden="true">
              {change.number}
            </span>
            <div>
              {change.beside ? (
                <strong>
                  <span className="visually-hidden">{`Change ${change.number}: `}</span>
                  {change.where}
                </strong>
              ) : (
                <TextButton className={styles.place} onClick={() => onShow(change.number)}>
                  <span className="visually-hidden">{`Change ${change.number}: `}</span>
                  {change.where}
                </TextButton>
              )}
              <p className={styles.lines}>{change.note ?? <Differences stretches={change.stretches} />}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

const layerWords: Record<string, string> = {
  organisation: "Your organisation’s limits say",
  default: "Your usual limits say",
  job: "The limits of this job say",
};

/** What the server says when it asks despite a permission, the one that weighs most first. A repeat is asked about whatever was read. */
const DESPITE: readonly (readonly [RegExp, string])[] = [
  [/^(?:Exactly this was already done|This job has already sent exactly this|The same was done after)\b/, "This repeats something it has already done, so it has to ask all the same."],
  [/^This may repeat an earlier action\b/, "This may repeat something it has already done, so it has to ask all the same."],
  [/^With this action it could send private material out\b/, "What it has read means that it has to ask all the same."],
  [/^Dobby assumed\b/, "This may rest on something that nobody has confirmed, so it has to ask all the same."],
];

/** Why it asks although it may do such things. No cause is told that the server does not name. */
function despite({ exposure }: Pick<Action, "exposure">): string {
  return DESPITE.find(([says]) => exposure.some((line) => says.test(line)))?.[1] ?? "This one has to ask all the same.";
}

/** The permission that applies, and who set it. */
export function ruleWords(action: Action, job: JobDetail): string | null {
  const permission = job.limits.permissions[action.verb];
  if (permission === undefined) return null;
  const source = job.limits.sources.find((each) => each.field === `permissions.${action.verb}` || each.field === "permissions");
  const line = job.brief.clauses.find((clause) => clause.id === source?.clause_id);
  const says = line ? `Line ${line.number} of the brief says` : (layerWords[source?.layer ?? ""] ?? "The limits say");
  const rule = {
    ask: `that a person decides before this job may ${verbWords[action.verb]} anything.`,
    allow: `that it may ${verbWords[action.verb]} without asking. ${despite(action)}`,
    deny: `that this job may not ${verbWords[action.verb]}.`,
  }[permission];
  return `${says} ${rule}`;
}

/** The reasons in words. The agent's own is last: it is the one that nobody has checked. */
export function Why({ action, job, stage }: { action: Action; job: JobDetail; stage: Stage }) {
  const rule = stage.rule ?? ruleWords(action, job);
  return (
    <>
      <section className={styles.reasons} aria-labelledby="why-title">
        <h3 id="why-title">{stage.whyHeading}</h3>
        <ul>
          {action.exposure.map((line) => (
            <li key={line} className={isAssumed(line) ? styles.assumed : undefined}>
              <Reason line={line} />
            </li>
          ))}
          {rule && <li>{rule}</li>}
        </ul>
      </section>
      {action.reason && (
        <section className={styles.agent} aria-labelledby="agent-title">
          <h3 id="agent-title">Dobby’s own reason</h3>
          <p>“{action.reason}”</p>
        </section>
      )}
    </>
  );
}

/** What Dobby supplied and nobody has confirmed is blue here as everywhere. */
const isAssumed = (line: string) => /^(Dobby|It) assumed\b/.test(line);

/** The fact in bold, and the names or the detail that come after it. */
function Reason({ line }: { line: string }) {
  const [, fact, rest] = /^(.+?)(?:: |(?<=\.) )(.+)$/s.exec(line) ?? [];
  if (fact === undefined || rest === undefined) return <strong>{line}</strong>;
  return (
    <>
      <strong>{fact.replace(/\.$/, "")}.</strong>
      <span>{rest}</span>
    </>
  );
}
