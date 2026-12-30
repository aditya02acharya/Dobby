import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import type { Attention, JobCard } from "@/api/contract";
import { ButtonLink } from "@/components/Button";
import { Hatching } from "@/components/Gauge";
import { When } from "@/components/When";
import { sameTitles } from "@/lib/titles";
import { LimitNeed } from "./LimitNeed";
import { ModelNeed } from "./ModelNeed";
import styles from "./Needs.module.css";
import { QuestionNeed } from "./QuestionNeed";
import { LessonNeed, UnknownNeed } from "./YesOrNo";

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

/** What only this person can decide, each decided where it is asked when that is possible. */
export function Needs({ items, jobs }: { items: readonly Attention[]; jobs: readonly JobCard[] }) {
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
              askedAt={askedAt.get(each.job_id ?? "")}
              onSettled={(words) => setSettled((now) => [...now, { item: each, words, place }].toSorted((a, b) => a.place - b.place))}
            />
          ),
        )}
      </ul>
    </>
  );
}

function Need({ item, askedAt, onSettled }: NeedProps & { askedAt: string | undefined }) {
  return (
    <li className={styles.need} data-blocking={item.blocking || undefined}>
      <Holding item={item} askedAt={askedAt} />
      <h3>{headingOf(item)}</h3>
      <Decision item={item} onSettled={onSettled} />
    </li>
  );
}

/** Which job it is about, and whether that job has stopped for it. */
function Holding({ item, askedAt }: { item: Attention; askedAt: string | undefined }) {
  if (item.job_id === null) return null;
  const job = (
    <Link to="/jobs/$id" params={{ id: item.job_id }}>
      {item.job_title}
    </Link>
  );
  if (item.kind === "lesson") return <p className={styles.about}>Learnt from {job}</p>;
  return (
    <p className={styles.about}>
      {item.blocking && <Hatching />}
      <span>
        {job}
        {askedAt && (
          <>
            , asked for <When at={askedAt} as="afterVerb" />,
          </>
        )}{" "}
        {item.blocking ? "has stopped until you decide" : "goes on meanwhile"}
      </span>
    </p>
  );
}

function headingOf(item: Attention): string {
  switch (item.kind) {
    case "limit":
      return "Give it more, or let it finish?";
    case "day_limit":
      return "Today’s money is spent. Allow more, or let it wait for tomorrow?";
    case "model":
      return "Which model should go on with it?";
    case "lesson":
      return `“${item.text}”`;
    default:
      return item.text;
  }
}

function Decision({ item, onSettled }: NeedProps) {
  switch (item.kind) {
    case "question":
      return <QuestionNeed item={item} onSettled={onSettled} />;
    case "unknown_action":
      return <UnknownNeed item={item} onSettled={onSettled} />;
    case "limit":
    case "day_limit":
      return <LimitNeed item={item} onSettled={onSettled} />;
    case "model":
      return <ModelNeed item={item} onSettled={onSettled} />;
    case "lesson":
      return <LessonNeed item={item} onSettled={onSettled} />;
    default:
      return <Elsewhere item={item} />;
  }
}

/** A decision that needs more than a line to make, so it is made on a page of its own. */
function Elsewhere({ item }: { item: Attention }) {
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      <p className={styles.acts}>
        {item.action && item.job_id !== null ? (
          <ButtonLink look="ink" to="/jobs/$id/approve/$actionId" params={{ id: item.job_id, actionId: item.action.id }}>
            Read it and decide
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
      <span className="quiet">{headingOf(item)}</span>
      <strong className="ink">{words}</strong>
    </li>
  );
}
