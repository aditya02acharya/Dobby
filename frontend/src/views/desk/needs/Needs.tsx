import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import type { Action, Attention, JobCard } from "@/api/contract";
import { useJob } from "@/api/jobs";
import { ButtonLink } from "@/components/Button";
import { When } from "@/components/When";
import { sameTitles } from "@/lib/titles";
import { arrivedWords, askWords } from "@/lib/words";
import { effectOf, readRemarks } from "@/views/approval/effect";
import { Ask } from "@/views/job/digest/Ask";
import { isUntouched } from "@/views/job/headline";
import { FaultNeed } from "./FaultNeed";
import { Finish } from "./Finish";
import { LimitNeed } from "./LimitNeed";
import { ModelNeed } from "./ModelNeed";
import styles from "./Needs.module.css";
import { askOf, QuestionNeed } from "./QuestionNeed";
import { StandingNeed } from "./StandingNeed";
import { UnknownNeed } from "./UnknownNeed";

export interface NeedProps {
  item: Attention;
  /** Says what came of the decision. It stays on the desk in place of the question. */
  onSettled: (words: string) => void;
}

interface Settled {
  item: Attention;
  words: string;
  /** Where it stood, so that nothing below it jumps. */
  place: number;
}

export interface NeedsProps {
  items: readonly Attention[];
  /** Those under way, to tell two of the same title apart. */
  jobs: readonly JobCard[];
  /** On the page of the job itself, which need not be named. */
  here?: boolean;
  /** Beside the question there: which one of several it is. */
  aside?: ReactNode;
  /** Under the question there: which one comes after it. */
  after?: ReactNode;
}

/** What an item asks. */
export function titleOf({ kind, action, text }: Attention): string {
  if (action && kind === "approval") return askWords(action);
  return action && kind === "unknown_action" ? arrivedWords(action) : text;
}

/** What only this person can decide, each decided where it is asked when that is possible. */
export function Needs({ items, jobs, here = false, aside, after }: NeedsProps) {
  const askedAt = sameTitles(jobs);
  const [settled, setSettled] = useState<readonly Settled[]>([]);
  const isSettled = (id: string) => settled.some((each) => each.item.id === id);
  const shown: (Attention | Settled)[] = items.filter((item) => !isSettled(item.id));
  for (const each of settled) shown.splice(each.place, 0, each);
  if (shown.length === 0) return null;
  return (
    <>
      <h2 className="visually-hidden">For you to decide</h2>
      <ul className={styles.needs}>
        {shown.map((each, place) =>
          "words" in each ? (
            <Answered key={each.item.id} settled={each} />
          ) : (
            <Need
              key={each.id}
              item={each}
              here={here}
              aside={aside}
              after={after}
              askedAt={askedAt.get(each.job_id ?? "")}
              onSettled={(words) => setSettled((now) => [...now, { item: each, words, place }].toSorted((a, b) => a.place - b.place))}
            />
          ),
        )}
      </ul>
    </>
  );
}

function Need({ item, here, aside, after, askedAt, onSettled }: NeedProps & { here: boolean; aside: ReactNode; after: ReactNode; askedAt: string | undefined }) {
  return (
    <li className={styles.need} data-here={here || undefined}>
      {!here && <Holding item={item} askedAt={askedAt} />}
      <div className={styles.top}>
        <h3 dir="auto">{titleOf(item)}</h3>
        {aside}
      </div>
      {item.may_answer ? <Decision item={item} here={here} onSettled={onSettled} /> : <Waits item={item} />}
      {after}
    </li>
  );
}

/** Which job it is about. */
function Holding({ item, askedAt }: { item: Attention; askedAt: string | undefined }) {
  if (item.job_id === null) return null;
  const job = (
    <Link to="/jobs/$id" params={{ id: item.job_id }}>
      {item.job_title}
    </Link>
  );
  return (
    <p className={styles.about}>
      {job}
      {askedAt && (
        <>
          , asked for <When at={askedAt} as="afterVerb" />
        </>
      )}
    </p>
  );
}

/** An agent writes the reason for what it proposes to itself or to the person, so it is quoted beside the exact words and nowhere else. */
const reasonOf = ({ kind, detail }: Attention): string => (kind === "approval" ? "" : detail);

/** For somebody who may read the job and not decide in it. */
function Waits({ item }: { item: Attention }) {
  const names = useJob(item.job_id ?? "").data?.may_answer ?? [];
  return <Ask ask={{ id: item.id, look_for: reasonOf(item), ...(item.question && askOf(item.question)) }} waitsFor={names} onAnswer={() => undefined} />;
}

function Decision({ item, here, onSettled }: NeedProps & { here: boolean }) {
  switch (item.kind) {
    case "question":
      return <QuestionNeed item={item} onSettled={onSettled} />;
    case "unknown_action":
      return <UnknownNeed item={item} onSettled={onSettled} />;
    case "limit":
    case "day_limit":
      return <LimitNeed item={item} onSettled={onSettled} />;
    case "fault":
      return <FaultNeed item={item} onSettled={onSettled} />;
    case "standing":
      return <StandingNeed item={item} onSettled={onSettled} />;
    case "model":
    case "outage":
      return <ModelNeed item={item} onSettled={onSettled} />;
    case "away":
      return <AwayNeed item={item} onSettled={onSettled} />;
    default:
      return <Elsewhere item={item} here={here} />;
  }
}

/** What Dobby runs programs in does not answer. Only a job that waits alone can be told to finish here. */
function AwayNeed({ item, onSettled }: NeedProps) {
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      <div className={styles.acts}>
        <ButtonLink to="/setup" search={{ part: "system" }}>
          See what is wrong
        </ButtonLink>
        {item.job_id !== null && <Finish job={item.job_id} onSettled={onSettled} />}
      </div>
    </>
  );
}

/** Dobby asks before it checks, so somebody may be about to send what nothing has looked at. */
function Unseen({ item, action }: { item: Attention; action: Action }) {
  const job = useJob(item.job_id ?? "").data;
  const { outside } = readRemarks(action.destination_note);
  const { done } = effectOf(action);
  const isUnseen = job !== undefined && isUntouched(job);
  if (!outside && !isUnseen) return null;
  return <p>{[outside && `It goes ${outside.replace(/^O/, "o")}.`, isUnseen && `After your yes it is ${done} as it stands, before any check.`].filter(Boolean).join(" ")}</p>;
}

/** A decision that needs more than a line to make, so it is made on a page of its own. */
function Elsewhere({ item, here }: { item: Attention; here: boolean }) {
  return (
    <>
      {reasonOf(item) && <p>{reasonOf(item)}</p>}
      {item.action && <Unseen item={item} action={item.action} />}
      <p className={styles.acts}>
        {item.action && item.job_id !== null ? (
          <ButtonLink look="ink" to="/jobs/$id/approve/$actionId" params={{ id: item.job_id, actionId: item.action.id }}>
            {/* On the page of the job its words stand below already. */}
            {here ? "Say yes or no" : "Read it and decide"}
          </ButtonLink>
        ) : item.kind === "tool_change" ? (
          <ButtonLink to="/setup" search={{ part: "connections" }}>
            Compare the two
          </ButtonLink>
        ) : (
          item.job_id !== null && (
            <ButtonLink to="/jobs/$id" params={{ id: item.job_id }}>
              Open the job
            </ButtonLink>
          )
        )}
        {item.action?.destination && !item.text.includes(item.action.destination) && <span className="quiet small">{`To ${item.action.destination}`}</span>}
      </p>
    </>
  );
}

/** The button that had the keyboard is gone, so what came of it takes the keyboard over. */
function Answered({ settled: { item, words } }: { settled: Settled }) {
  const line = useRef<HTMLLIElement>(null);
  useEffect(() => line.current?.focus({ preventScroll: true }), []);
  return (
    <li ref={line} className={styles.answered} tabIndex={-1}>
      <span className="quiet">{titleOf(item)}</span>
      <strong className="ink">{words}</strong>
    </li>
  );
}
