import type { JobDetail } from "@/api/contract";
import { Patch } from "@/components/Patches";
import { count, duration } from "@/lib/time";
import styles from "./Course.module.css";
import type { Pressing } from "./Press";
import { Press } from "./Press";
import type { Stage } from "./stages";
import { useFew } from "./useFew";

/** The first sentence of what a check says. The rest is one press away. */
const firstSentence = (text: string): string => /^.*?[.!?](?=\s|$)/su.exec(text)?.[0] ?? text;

/** Shorter checking is not named: nobody asks where the time went. */
const LONG_CHECKING = 300;

interface FoundProps extends Pressing {
  stage: Stage;
  job: JobDetail;
  me: string | undefined;
  when: (at: string) => string;
  /** Several stages are told as one. */
  isMerged: boolean;
  /** More may still be found. */
  isGoing: boolean;
}

/** What the checks found after what stands beside it was made. A fault and its passing stand together. */
export function Found({ stage, job, me, when, at, choose, isMerged, isGoing }: FoundProps) {
  const { findings, passed, made, checked } = stage;
  const [shown, more] = useFew(findings, ({ passedAt, acceptedBy }) => passedAt === null && acceptedBy === "", " that failed");
  // Where nothing was made there was nothing to check, and the empty place says that already.
  const [notMade, moreNotMade] = useFew(made.length > 0 ? stage.notMade : []);
  if (findings.length + passed + notMade.length === 0) {
    // An empty place could also mean that nothing was wrong.
    const versions = made.filter((each) => each.kind === "version");
    return versions.length > 0 && versions.every((each) => !each.isChecked) && !isGoing ? <p className={`${styles.found} ${styles.label}`}>Not checked</p> : <div />;
  }
  const fileOf = (id: string) => (job.deliverables.length > 1 ? job.deliverables.find((each) => each.id === id)?.title : undefined);
  return (
    <ul className={styles.found}>
      {shown.map((finding) => (
        <li key={finding.seq}>
          <Press seq={finding.seq} at={at} choose={choose}>
            <Patch status="failed" />
            <span>
              {fileOf(finding.deliverable) && <bdi className={styles.label}>{fileOf(finding.deliverable)}</bdi>}
              {finding.still && <b>Still: </b>}
              <bdi dir="auto">{firstSentence(finding.text)}</bdi>
            </span>
            {finding.passedAt && (
              <>
                <Patch status="passed" />
                <span>{finding.passedOn === null ? `Passed, ${when(finding.passedAt)}` : `Passed on version ${finding.passedOn}`}</span>
              </>
            )}
            {finding.acceptedBy && (
              <>
                <Patch status="waived" />
                <span>Accepted by {finding.acceptedBy === me ? "you" : <bdi>{finding.acceptedBy}</bdi>}</span>
              </>
            )}
          </Press>
        </li>
      ))}
      {more && <li>{more}</li>}
      {/* Of several stages as one, what failed on the first may have passed on the last. */}
      {passed > 0 && (!isMerged || findings.length === 0) && (
        <li className={styles.count}>
          <Patch status="passed" />
          <span>{findings.length > 0 ? `${passed} ${passed === 1 ? "other" : "others"} passed` : `${count(passed, "check")} passed`}</span>
        </li>
      )}
      {notMade.map(({ seq, name }) => (
        <li key={seq}>
          <Press seq={seq} at={at} choose={choose}>
            <Patch status="could_not_run" />
            <span>
              Could not be checked: <bdi dir="auto">{name}</bdi>
            </span>
          </Press>
        </li>
      ))}
      {moreNotMade && <li>{moreNotMade}</li>}
      {checked >= LONG_CHECKING && <li className={styles.label}>{`Checked for ${duration(checked)}`}</li>}
    </ul>
  );
}
