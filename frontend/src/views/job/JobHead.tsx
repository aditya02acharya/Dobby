import { Link } from "@tanstack/react-router";
import { Fragment } from "react";
import { useDesk } from "@/api/desk";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { Stamp } from "@/components/Stamp";
import { useLive, useLiveText } from "@/events/live";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { goesOn } from "@/lib/words";
import styles from "./JobHead.module.css";
import { mayAnswer } from "./brief/standing";
import { toList, useDeciding } from "./digest/deciding";
import { isFindable } from "./digest/spots";
import type { Named, Worth } from "./digest/standing";
import { lineOf, worthOf } from "./digest/standing";
import { awayOn, headlineOf, isAwayLong, isUntouched, pauseOf, stepOf } from "./headline";
import { useItems } from "./items";
import { GoOnButton } from "./limits/Verbs";
import { useProof } from "./proof";
import { EarlierActs, EarlierWords } from "./rounds/Earlier";
import { Sent } from "./Sent";

/** What this job is called, how it stands, and at the right what it does now or how it came out. */
export function JobHead() {
  const { job, ended, earlier } = useProof();
  const me = useSession().data?.person?.name;
  const isPhone = useIsPhone();
  return (
    <header className={styles.head}>
      <div className={styles.title}>
        <h1 dir="auto">{job.title}</h1>
        {earlier ? <EarlierWords round={earlier} /> : ended ? <TheLine /> : <NowLine />}
        {me !== undefined && job.requested_by !== me && <p className="quiet">{`Asked for by ${job.requested_by}`}</p>}
      </div>
      {/* While it works or an earlier round is open, a phone keeps this in sight with what can be pressed. */}
      {(!isPhone || (ended && !earlier)) && (
        <div className={styles.standsAt}>
          {!isPhone && <EarlierActs />}
          <StandsAt />
        </div>
      )}
    </header>
  );
}

/** What Dobby does at this second, or the stamp once the job has come to rest. */
export function StandsAt() {
  const { job, mayAct } = useProof();
  const isPhone = useIsPhone();
  const live = useLive(job.id).findLast((event) => event.kind === "activity" && !event.data["strand_id"]);
  const isDrafting = useLiveText(job.id) !== null;
  const items = useItems();
  const away = awayOn(items);
  // An answer comes before going on, and only one step is filled.
  const asksMe = items.some((item) => item.may_answer);
  const now = useNow();
  if (goesOn(job)) {
    const step = away || isAwayLong(job, now) ? "" : stepOf(job, isDrafting, live?.data["activity"]);
    return step ? (
      <p className={styles.step}>
        <strong>Now</strong> <bdi>{step.replace(/[.…]$/, "")}</bdi>
      </p>
    ) : null;
  }
  return (
    <>
      <Stamp job={job} size={isPhone ? "small" : "usual"} />
      {/* What stopped it by itself has buttons of its own above the work. */}
      {mayAct && pauseOf(job) && <GoOnButton isFirst={!asksMe} />}
    </>
  );
}

/** Where it stands while it has not ended, and then whether anybody is needed. */
function NowLine() {
  const { job, mayAct } = useProof();
  const live = useLiveText(job.id);
  const stoppedSince = useDesk().data?.stopped_since ?? null;
  const now = useNow();
  const items = useItems();
  const { digest } = useDeciding();
  const { how, needs, rest } = headlineOf({ job, live, now, stoppedSince, items, mayAct });
  const worth = how === "" && job.status === "waiting" && !isUntouched(job) ? worthOf(job, digest) : null;
  return (
    <p>
      {how} {worth && <WorthWords worth={worth} />} {needs && <strong>{needs}</strong>} {rest && <span className="quiet">{rest}</span>}
      {job.time.unlikely_to_fit && ` This may not fit in the time it has. ${job.time.unlikely_to_fit}`}
    </p>
  );
}

/** What is not ready, by name. Each leads to its place. */
function WorthWords({ worth }: { worth: Worth }) {
  const { at, turnTo } = useDeciding();
  return (
    <>
      <strong>{worth.words}</strong>{" "}
      {worth.places.map((place, index) => (
        <Fragment key={place.key}>
          {index > 0 && ", "}
          <Place place={place} />
        </Fragment>
      ))}
      {worth.more > 0 && (
        <>
          {" and "}
          {/* Where the list is on the page already, it says them all. */}
          {at ? <TextButton onClick={() => turnTo(toList)}>{`${worth.more} more`}</TextButton> : `${worth.more} more`}
        </>
      )}
      {worth.places.length > 0 && "."}
    </>
  );
}

function Place({ place: { name, spot, key } }: { place: Named }) {
  const { job } = useProof();
  const { show } = useDeciding();
  if (!spot || !isFindable(job, spot)) return <bdi>{name}</bdi>;
  return (
    <TextButton onClick={() => show(key, spot)}>
      <bdi>{name}</bdi>
    </TextButton>
  );
}

/** What the result is worth, what went out, what is needed and what came of it. */
export function TheLine() {
  const { job, mayAct } = useProof();
  const { digest, open, decided } = useDeciding();
  const { worth, sent, needs, came, look } = lineOf({ job, digest, open: open.length, mine: open.filter((ask) => mayAnswer(ask, mayAct)).length, hasDecided: decided.length > 0 });
  const parts = [
    worth && <WorthWords worth={worth} />,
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
    look && <Place place={look} />,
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
  const { job, ended } = useProof();
  return (
    <Link to="/jobs/$id/replay" params={{ id: job.id }}>
      {ended ? "How it went" : "How it went so far"}
    </Link>
  );
}
