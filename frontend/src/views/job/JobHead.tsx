import { Link } from "@tanstack/react-router";
import type { JobDetail, Outcome } from "@/api/contract";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { PatchFor, PatchStrip } from "@/components/Patches";
import { Popover } from "@/components/Popover";
import { StampButton } from "@/components/Stamp";
import { When } from "@/components/When";
import { useLive } from "@/events/live";
import { openChecks } from "@/lib/checks";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { jobStatusWords } from "@/lib/words";
import { FinishButton } from "./limits/Verbs";
import { GapList } from "./GapList";
import styles from "./JobHead.module.css";
import { useProof } from "./proof";

/** What this job is for, what it is doing now, and how it stands. */
export function JobHead() {
  const { job, ended } = useProof();
  const me = useSession().data?.person?.name;
  const isPhone = useIsPhone();
  return (
    <header className={styles.head}>
      <div className={styles.title}>
        <h1>{job.title}</h1>
        <p className="quiet">
          {!isPhone && job.brief.purpose} Asked for by {job.requested_by === me ? "you" : job.requested_by}, <When at={job.created_at} />.{" "}
          <Link to="/jobs/$id/replay" params={{ id: job.id }}>
            Replay
          </Link>
        </p>
      </div>
      <div className={styles.now}>
        {ended ? <Ended /> : <Activity />}
        {job.if_stopped_now && !ended && <IfStopped outcome={job.if_stopped_now} />}
      </div>
      {!isPhone && <Stamped />}
    </header>
  );
}

/** The stamp, with every check behind it. On a phone it stays at the top of the screen with Pause and Stop. */
export function Stamped() {
  const { job, ended } = useProof();
  const isPhone = useIsPhone();
  return (
    <Popover
      trigger={<StampButton job={job} size={isPhone ? "small" : "usual"} />}
      title={ended ? "How it was decided" : "What is still open"}
      align={isPhone ? "start" : "end"}
    >
      {(close) => <Standing onGo={close} />}
    </Popover>
  );
}

const endWords: Partial<Record<JobDetail["status"], string>> = { cancelled: "Stopped", blocked: "Ended" };

function Ended() {
  const { job } = useProof();
  return (
    <p>
      {endWords[job.status] ?? "Finished"} {job.finished_at && <When at={job.finished_at} as="afterVerb" />}
    </p>
  );
}

function Activity() {
  const { job } = useProof();
  const strands = job.strands.filter((strand) => strand.status === "running");
  const live = useLive(job.id).findLast((event) => event.kind === "activity" && !event.data["strand_id"]);
  const said = live?.data["activity"];
  return (
    <p>
      {(typeof said === "string" && said) || job.activity || jobStatusWords[job.status]}{" "}
      {strands.length > 1 && (
        <Popover trigger={<TextButton>{`${strands.length} at work`}</TextButton>} title="At work now" align="end">
          <Strands job={job} />
        </Popover>
      )}
    </p>
  );
}

/** Who does what. A list to look something up in, not the way to follow the work. */
function Strands({ job }: { job: JobDetail }) {
  const live = useLive(job.id);
  const doing = (id: string, stored: string) => {
    const said = live.findLast((event) => event.kind === "activity" && event.data["strand_id"] === id)?.data["activity"];
    return typeof said === "string" ? said : stored;
  };
  return (
    <ul className={styles.strands}>
      {job.strands.map((strand) => (
        <li key={strand.id}>
          <p>
            <strong>{strand.title}</strong> {strand.role === "assistant" && <span className="quiet">by an assistant</span>}
          </p>
          <p>{strand.status === "running" ? doing(strand.id, strand.activity) : strand.result || "Ended"}</p>
          {strand.assignment && <p className="quiet small">{strand.assignment}</p>}
          <p className="quiet small">{`${count(strand.steps, "step")}, ${formatMoney(strand.spent_usd)}`}</p>
        </li>
      ))}
    </ul>
  );
}

function IfStopped({ outcome }: { outcome: Outcome }) {
  const words = outcome.status === "complete" ? "complete" : `${jobStatusWords[outcome.status].toLowerCase()}, ${count(outcome.gaps.length, "gap")}`;
  return (
    <p className="small">
      <Popover trigger={<TextButton>{`If it stopped now: ${words}`}</TextButton>} title="If it stopped now" align="end">
        {(close) => (
          <div className={styles.stopped}>
            <p>{outcome.headline}</p>
            <GapList gaps={outcome.gaps} onGo={close} />
            {outcome.disclosures.map((each) => (
              <p key={each} className="quiet small">
                {each}
              </p>
            ))}
            <FinishButton />
          </div>
        )}
      </Popover>
    </p>
  );
}

/** Behind the stamp: every check that stands between the job and completion, worst first. */
function Standing({ onGo }: { onGo: () => void }) {
  const { job, go, open, ended } = useProof();
  const rank = ["failed", "could_not_run", "stale", "running", "not_run"];
  const left = openChecks(job.checks).toSorted((a, b) => rank.indexOf(a.status) - rank.indexOf(b.status));
  return (
    <div className={styles.standing}>
      <PatchStrip checks={job.checks} ended={ended} />
      <ul>
        {left.map((check) => {
          const line = job.brief.clauses.find((clause) => clause.id === check.clause_id);
          return (
            <li key={check.id}>
              <PatchFor status={check.status} />
              <TextButton
                onClick={() => {
                  go({ clause: line?.id, check: check.proofs.length > 0 ? check.id : undefined });
                  open("brief");
                  onGo();
                }}
              >
                {line ? `Line ${line.number}. ${check.name}` : check.name}
              </TextButton>
            </li>
          );
        })}
      </ul>
      {left.length === 0 && job.checks.length > 0 && <p>Every check that has to pass has passed, or was accepted by a person.</p>}
    </div>
  );
}
