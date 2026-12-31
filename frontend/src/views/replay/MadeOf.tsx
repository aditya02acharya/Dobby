import type { ActionStatus, JobDetail } from "@/api/contract";
import { actionStatusWords, numberWord } from "@/lib/words";
import styles from "./Course.module.css";
import { Cutting } from "./Cutting";
import type { Pressing } from "./Press";
import { Press } from "./Press";
import type { Stage } from "./stages";
import { spanWords } from "./story";
import { useFew } from "./useFew";

/** What was asked for and did not come about. */
const NOT_DONE: ReadonlySet<ActionStatus> = new Set(["denied", "voided", "expired", "failed"]);

interface MadeOfProps extends Pressing {
  stage: Stage;
  job: JobDetail;
  me: string | undefined;
  when: (at: string) => string;
  isFolded: boolean;
}

/** What came of it: the versions as cuttings of the sheet, and what went out. */
export function MadeOf({ stage, job, me, when, at, choose, isFolded }: MadeOfProps) {
  const by = (name: string) => (name === me ? "you" : <bdi>{name}</bdi>);
  const [shown, more] = useFew(stage.made);
  // One that is over is nothing that anybody can use in an earlier round.
  const stuck = isFolded ? undefined : stage.inputs.find(({ kind }) => kind === "stuck");
  const drawn = shown.map((made) => {
    if (made.kind === "action") {
      const action = job.actions.find((each) => each.id === made.action);
      if (!action) return null;
      const isDone = action.status === "confirmed";
      return (
        <Press key={made.seq} seq={made.seq} at={at} choose={choose} className={`${styles.action} ${NOT_DONE.has(action.status) ? styles.notDone : ""}`}>
          <b>
            <bdi>{action.title}</bdi>
          </b>
          {/* That it waits is said by the break above it. */}
          {action.status !== "proposed" && (
            <span>
              <span>
                {action.decided_by && action.status !== "denied" && <>Approved by {by(action.decided_by)}. </>}
                {actionStatusWords[action.status]}
                {action.decided_by && action.status === "denied" && <> by {by(action.decided_by)}</>}
                {!isDone && action.receipt && <bdi dir="auto" className={styles.label}>{action.receipt}</bdi>}
              </span>
              <time dateTime={made.at}>{when(made.at)}</time>
            </span>
          )}
        </Press>
      );
    }
    const file = job.deliverables.find((each) => each.id === made.deliverable);
    if (!file) return null;
    const isOnly = job.deliverables.length === 1;
    return (
      <Press key={made.seq} seq={made.seq} at={at} choose={choose} className={styles.version}>
        <span className={styles.name}>
          <b>
            {!isOnly && (
              <>
                <bdi>{file.title}</bdi>,{" "}
              </>
            )}
            {isOnly ? spanWords("Version", made.first, made.number) : spanWords("Version", made.first, made.number).toLowerCase()}
            {made.by && <>, by {by(made.by)}</>}
          </b>
          <time dateTime={made.at}>{when(made.at)}</time>
        </span>
        <Cutting job={job.id} file={file} number={made.number} before={made.before} first={made.first} isFolded={isFolded} />
      </Press>
    );
  });
  return (
    <>
      {stuck && (
        <Press seq={stuck.seq} at={at} choose={choose} className={styles.took}>
          Dobby got stuck here
        </Press>
      )}
      {drawn}
      {more && <p>{more}</p>}
    </>
  );
}

/** The files that were promised and are not there at the end. */
export function NeverWritten({ job, tries }: { job: JobDetail; tries: number }) {
  return job.deliverables
    .filter(({ current_version }) => current_version === 0)
    .map(({ id, title }) => (
      <div key={id} className={styles.nothing}>
        <b>
          <bdi>{title}</bdi>
        </b>
        <span>{tries > 1 ? `Never written, in ${numberWord(tries).toLowerCase()} tries` : "Never written"}</span>
      </div>
    ));
}
