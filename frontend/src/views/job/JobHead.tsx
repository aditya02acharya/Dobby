import { Link } from "@tanstack/react-router";
import type { Check, JobDetail } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useModels } from "@/api/setup";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { PatchFor } from "@/components/Patches";
import { Popover } from "@/components/Popover";
import { StampButton } from "@/components/Stamp";
import { When } from "@/components/When";
import { useLive } from "@/events/live";
import { openChecks } from "@/lib/checks";
import { judgedWords } from "@/lib/judges";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { goesOn, jobStatusWords, nowWords } from "@/lib/words";
import { FinishButton } from "./limits/Verbs";
import { GapList } from "./GapList";
import styles from "./JobHead.module.css";
import { useProof } from "./proof";

/** What this job is called, what it is doing now, and how it stands. */
export function JobHead() {
  const { job, ended } = useProof();
  const me = useSession().data?.person?.name;
  return (
    <header className={styles.head}>
      <div className={styles.title}>
        <h1>{job.title}</h1>
        {ended ? <Ended /> : <Activity />}
        {me !== undefined && job.requested_by !== me && <p className="quiet">{`Asked for by ${job.requested_by}`}</p>}
      </div>
      {!useIsPhone() && <Stamped />}
    </header>
  );
}

/** The stamp, with every check behind it. On a phone it stays at the top of the screen with Pause and Stop. */
export function Stamped() {
  const { job } = useProof();
  const isPhone = useIsPhone();
  return (
    <Popover
      trigger={<StampButton job={job} size={isPhone ? "small" : "usual"} />}
      title={openedTitle(job)}
      align={isPhone ? "start" : "end"}
    >
      {(close) => <Standing onGo={close} />}
    </Popover>
  );
}

function openedTitle({ outcome, if_stopped_now: now }: JobDetail): string {
  if (outcome) return "How it was decided";
  return now ? `If it stopped now: ${jobStatusWords[now.status].toLowerCase()}` : "What is still open";
}

const endWords: Partial<Record<JobDetail["status"], string>> = { cancelled: "Stopped", blocked: "Ended" };

/** When it ended, what it cost, and the way to how it went. */
export function Ended() {
  const { job } = useProof();
  return (
    <p className="quiet">
      {endWords[job.status] ?? "Finished"} {job.finished_at && <When at={job.finished_at} as="afterVerb" />}
      {` for ${formatMoney(job.spend.spent_usd)}. `}
      <HowItWent />
    </p>
  );
}

function HowItWent() {
  const { job } = useProof();
  return (
    <Link to="/jobs/$id/replay" params={{ id: job.id }}>
      How it went
    </Link>
  );
}

function Activity() {
  const { job } = useProof();
  const stoppedSince = useDesk().data?.stopped_since;
  const helping = job.strands.filter((strand) => strand.role === "assistant" && strand.status === "running").length;
  const live = useLive(job.id).findLast((event) => event.kind === "activity" && !event.data["strand_id"]);
  if (stoppedSince && goesOn(job)) {
    return (
      <p>
        Stands still since <When at={stoppedSince} />.
      </p>
    );
  }
  return (
    <p>
      {nowWords(job, live?.data["activity"])}{" "}
      {job.status !== "paused" && helping > 0 && (
        <Popover trigger={<TextButton>{count(helping, "assistant")}</TextButton>} title="Assistants">
          <Strands job={job} />
        </Popover>
      )}
    </p>
  );
}

/** Which assistant does what. A list to look something up in, not the way to follow the work. */
function Strands({ job }: { job: JobDetail }) {
  const live = useLive(job.id);
  const doing = (id: string, stored: string) => {
    const said = live.findLast((event) => event.kind === "activity" && event.data["strand_id"] === id)?.data["activity"];
    return typeof said === "string" ? said : stored;
  };
  return (
    <ul className={styles.strands}>
      {job.strands.filter((strand) => strand.role === "assistant").map((strand) => (
        <li key={strand.id}>
          <p>
            <strong>{strand.title}</strong>
          </p>
          <p>{strand.status === "running" ? doing(strand.id, strand.activity) : strand.result || "Ended"}</p>
        </li>
      ))}
    </ul>
  );
}

const RANK: readonly Check["status"][] = ["failed", "could_not_run", "stale", "running", "not_run", "waived"];

/**
 * Behind the stamp: what stands between the job and completion, and all that was checked. It is the
 * one place for that, so nothing of it is said anywhere else.
 */
function Standing({ onGo }: { onGo: () => void }) {
  const { job, ended } = useProof();
  const isPhone = useIsPhone();
  const models = useModels().data;
  const { outcome, if_stopped_now: now } = job;
  // The gaps name what is open. Without them the checks do.
  const gaps = outcome ? [] : (now?.gaps ?? []);
  const passed = job.checks.filter((check) => check.status === "passed");
  const open = [...openChecks(job.checks), ...job.checks.filter((check) => check.status === "waived")];
  return (
    <div className={styles.standing}>
      {now && !ended && (
        <>
          <p>{now.headline}</p>
          <GapList gaps={gaps} onGo={onGo} />
          <FinishButton onDone={onGo} />
        </>
      )}
      {outcome && outcome.shown.length > 0 && <Sentences title="Shown" sentences={outcome.shown} />}
      {outcome && isPhone && outcome.not_tried.length > 0 && <Sentences title="Not tried" sentences={outcome.not_tried} />}
      {gaps.length === 0 && <Checks checks={open.toSorted((a, b) => RANK.indexOf(a.status) - RANK.indexOf(b.status))} onGo={onGo} />}
      {passed.length > 0 && (
        <details>
          <summary>{judgedWords(passed, models)}</summary>
          <Checks checks={passed} onGo={onGo} />
        </details>
      )}
      {!ended && <HowItWent />}
    </div>
  );
}

function Sentences({ title, sentences }: { title: string; sentences: readonly string[] }) {
  return (
    <section>
      <h3>{title}</h3>
      <ul>
        {sentences.map((each) => (
          <li key={each}>{each}</li>
        ))}
      </ul>
    </section>
  );
}

function Checks({ checks, onGo }: { checks: readonly Check[]; onGo: () => void }) {
  const { go, open } = useProof();
  return (
    <ul className={styles.checks}>
      {checks.map((check) => (
        <li key={check.id}>
          <PatchFor status={check.status} />
          <span>
            <TextButton
              onClick={() => {
                go({ clause: check.clause_id ?? undefined, check: check.id, claim: undefined });
                open("evidence");
                onGo();
              }}
            >
              {check.name}
            </TextButton>
            {check.status === "waived" && <span className="quiet small">{`Accepted by ${check.waived_by ?? "a person"}`}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
