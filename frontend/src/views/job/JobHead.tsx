import { Link } from "@tanstack/react-router";
import { Fragment } from "react";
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
import { count } from "@/lib/time";
import { useIsNarrow, useIsPhone } from "@/lib/useMediaQuery";
import { goesOn, jobStatusWords, nowWords } from "@/lib/words";
import { FinishButton } from "./limits/Verbs";
import styles from "./JobHead.module.css";
import { assistantsOf, isAtWork } from "./assistants/atWork";
import { mayAnswer } from "./brief/standing";
import { toList, useDeciding } from "./digest/deciding";
import { isFindable } from "./digest/spots";
import type { Named } from "./digest/standing";
import { lineOf } from "./digest/standing";
import { useProof } from "./proof";
import { EarlierActs, EarlierWords } from "./rounds/Earlier";
import { nothingChosen } from "./rounds/Rounds";
import { Sent } from "./Sent";
import { chosenIn } from "./why/Why";

/** What this job is called, what it is doing now, and how it stands. */
export function JobHead() {
  const { job, ended, earlier } = useProof();
  const me = useSession().data?.person?.name;
  const isPhone = useIsPhone();
  return (
    <header className={styles.head}>
      <div className={styles.title}>
        <h1>{job.title}</h1>
        {earlier ? <EarlierWords round={earlier} /> : !ended && <Activity />}
        {!earlier && <TheLine />}
        {me !== undefined && job.requested_by !== me && <p className="quiet">{`Asked for by ${job.requested_by}`}</p>}
      </div>
      {/* While it works or an earlier round is open, a phone keeps the stamp in sight with what can be pressed. */}
      {(!isPhone || (ended && !earlier)) && (
        <div className={styles.standsAt}>
          {!isPhone && <EarlierActs />}
          <Stamped />
        </div>
      )}
    </header>
  );
}

/** The stamp, with every check behind it. */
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

/** What the result is worth, what went out, what is needed and what came of it. */
export function TheLine() {
  const { job, ended, mayAct } = useProof();
  const { digest, open, decided, at: asked, show, turnTo } = useDeciding();
  const { worth, sent, needs, came, look } = lineOf({ job, digest, open: open.length, mine: open.filter((ask) => mayAnswer(ask, mayAct)).length, hasDecided: decided.length > 0 });
  const place = ({ name, spot, key }: Named) =>
    spot && isFindable(job, spot) ? (
      <TextButton key={key} onClick={() => show(key, spot)}>
        <bdi>{name}</bdi>
      </TextButton>
    ) : (
      <bdi key={key}>{name}</bdi>
    );
  // A job that waits has not come to anything yet. What is missing in it stands here all the same.
  const parts = [
    worth && (ended || worth.places.length > 0) && (
      <>
        <strong>{worth.words}</strong> {worth.places.map((each, at) => [at > 0 && ", ", place(each)])}
        {worth.more > 0 && (
          <>
            {" and "}
            {/* Where the list is on the page already, it says them all. */}
            {asked ? <TextButton onClick={() => turnTo(toList)}>{`${worth.more} more`}</TextButton> : `${worth.more} more`}
          </>
        )}
        {worth.places.length > 0 && "."}
      </>
    ),
    sent.length > 0 && (
      <span className={styles.went}>
        <Sent actions={sent} />
      </span>
    ),
    needs && <strong>{needs}</strong>,
    came && (
      <bdi dir="auto" className="pencil">
        {came}
      </bdi>
    ),
    look && place(look),
  ].filter(Boolean);
  if (parts.length === 0) return null;
  return (
    <p>
      {parts.map((part, at) => (
        // oxlint-disable-next-line react/no-array-index-key -- the parts have one order
        <Fragment key={at}>{part} </Fragment>
      ))}
    </p>
  );
}

export function HowItWent() {
  const { job } = useProof();
  return (
    <Link to="/jobs/$id/replay" params={{ id: job.id }}>
      How it went
    </Link>
  );
}

function Activity() {
  const { job, search, go } = useProof();
  const inSight = !useIsNarrow() && chosenIn(job, search) === null; // at the top of *Why*
  const stoppedSince = useDesk().data?.stopped_since;
  const helping = assistantsOf(job).filter(isAtWork).length;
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
      {nowWords(job, live?.data["activity"]).replace(/[^.…!?]$/, "$&.")}{" "}
      {job.time.unlikely_to_fit && `This may not fit in the time it has. ${job.time.unlikely_to_fit} `}
      {job.status !== "paused" && helping > 0 && !inSight && (
        <TextButton onClick={() => go({ claim: undefined, check: undefined, clause: undefined, why: undefined, panel: "evidence" })}>{count(helping, "assistant")}</TextButton>
      )}
      <StillHere />
    </p>
  );
}

/** While a later round is at work, the result it started from can be read as before. */
function StillHere() {
  const { job, go } = useProof();
  const before = job.rounds.findLast((round) => round.number < job.round && round.status === "done");
  if (!before) return null;
  return (
    <span className={styles.stillHere}>
      {`Round ${job.round}. `}
      <TextButton onClick={() => go({ ...nothingChosen, round: before.number })}>{`The result of round ${before.number}`}</TextButton> is still here.
    </span>
  );
}

const RANK: readonly Check["status"][] = ["failed", "could_not_run", "stale", "running", "not_run", "waived"];

/**
 * Behind the stamp: every check, with who judged it. What is open of them is told where it can be
 * decided, and here by the names of the checks.
 */
function Standing({ onGo }: { onGo: () => void }) {
  const { job, ended } = useProof();
  const models = useModels().data;
  const { outcome, if_stopped_now: now } = job;
  const passed = job.checks.filter((check) => check.status === "passed");
  const open = [...openChecks(job.checks), ...job.checks.filter((check) => check.status === "waived")];
  return (
    <div className={styles.standing}>
      {now && !ended && <FinishButton onDone={onGo} />}
      {outcome && outcome.shown.length > 0 && <Shown sentences={outcome.shown} />}
      <Checks checks={open.toSorted((a, b) => RANK.indexOf(a.status) - RANK.indexOf(b.status))} onGo={onGo} />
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

function Shown({ sentences }: { sentences: readonly string[] }) {
  return (
    <section>
      <h3>Shown</h3>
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
