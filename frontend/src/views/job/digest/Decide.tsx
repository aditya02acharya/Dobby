import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
import { useAnswerAsk, useStartChanges, useUndoAnswer } from "@/api/asks";
import { afterwards } from "@/api/afterwards";
import type { Ask as Question, AskAnswer } from "@/api/contract";
import { useResolveAction } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { useIsPhone } from "@/lib/useMediaQuery";
import { numberWord } from "@/lib/words";
import { BriefInWork } from "../brief/Brief";
import { mayAnswer } from "../brief/standing";
import { JobNeeds } from "../JobNeeds";
import { useProof } from "../proof";
import { leaveItOpen } from "./answers";
import { Ask, clearAnswer } from "./Ask";
import { decidedWords, toList, useDeciding } from "./deciding";
import styles from "./Digest.module.css";
import { isFindable, placeWords } from "./spots";
import { ToDo } from "./ToDo";

/** Above the work: one question, or what Dobby still has to do, or nothing. On a phone the lines come between, while it works. */
export function Decide() {
  const { ended, earlier } = useProof();
  const isPhone = useIsPhone();
  if (!ended) {
    return (
      <>
        <JobNeeds />
        {isPhone && <BriefInWork />}
      </>
    );
  }
  return earlier ? <DecidedThen /> : <DecideNow />;
}

function DecideNow() {
  const { job } = useProof();
  const { digest, at, hasList, isPlain, turns } = useDeciding();
  // Held here, because a question that somebody else has answered leaves the page with the refusal.
  const sending = { answer: useAnswerAsk(job.id), resolve: useResolveAction(job.id), start: useStartChanges(job.id) };
  const refused = sending.answer.error ?? sending.resolve.error ?? sending.start.error;
  /** The answer given last on this visit, so that a slip can be undone where it happened. */
  const [last, setLast] = useState<string | null>(null);
  const block = useRef<HTMLElement>(null);
  const seen = useRef(turns);
  // After a turn the page is back at its top, and the keyboard and a screen reader are at the new words.
  useEffect(() => {
    if (seen.current === turns) return;
    seen.current = turns;
    const first = block.current?.querySelector<HTMLElement>("[data-turn]");
    first?.focus({ preventScroll: true });
    block.current?.scrollIntoView({ block: "start" });
  }, [turns]);
  const said = digest.asks.find(({ id, given }) => id === last && given !== null && given.command_id === null);
  if (!at && !hasList && !said && !refused) return null;
  return (
    <section ref={block} className={styles.block} aria-label="To decide">
      {said && (at || !hasList) && <Said ask={said} takesFocus={!at} />}
      {at ? (
        <TheQuestion key={at.id} ask={at} sending={sending} onAnswered={() => setLast(at.id)} />
      ) : (
        hasList && (
          <>
            <h2 data-turn tabIndex={-1}>
              {isPlain ? "What is still open" : "What Dobby still has to do"}
            </h2>
            <ToDo />
          </>
        )
      )}
      {refused && <Problem error={refused} />}
    </section>
  );
}

function Said({ ask, takesFocus }: { ask: Question; takesFocus: boolean }) {
  const { job } = useProof();
  const { turnTo } = useDeciding();
  const undo = useUndoAnswer(job.id);
  return (
    <div className={styles.said}>
      <p {...(takesFocus && { "data-turn": "", tabIndex: -1 })}>
        <span className="ink">
          You decided: <bdi>{givenWords(ask)}</bdi>.
        </span>{" "}
        {decidedWords(ask) === "" && "Nothing in the work changes. "}
        <TextButton disabled={undo.isPending} onClick={() => afterwards(undo.mutateAsync(ask.id), () => turnTo(ask.id))}>
          Undo
        </TextButton>
      </p>
      {undo.error && <Problem error={undo.error} />}
    </div>
  );
}

const givenWords = ({ answers, given }: Question): string => {
  const own = [given?.words && `“${given.words}”`, ...(given?.files ?? [])].filter(Boolean).join(", ");
  return own || (given?.answer === null || !given ? "" : (answers[given.answer]?.label ?? ""));
};

interface Sending {
  answer: ReturnType<typeof useAnswerAsk>;
  resolve: ReturnType<typeof useResolveAction>;
  start: ReturnType<typeof useStartChanges>;
}

function TheQuestion({ ask, sending: { answer, resolve, start }, onAnswered }: { ask: Question; sending: Sending; onAnswered: () => void }) {
  const { job, mayAct } = useProof();
  const { digest, open, hasList, turnTo, after, point, show } = useDeciding();
  const next = after(ask);
  const action = job.actions.find(({ id }) => ask.covers.includes(`action:${id}`));

  /** Whether something arrived is told of the action itself. Other words would not settle it. */
  const isFact = ask.answers.some(({ act }) => act === "happened" || act === "did_not_happen");
  const isAtOnce = isFact || ask.answers.some(({ act }) => act === "go_on");

  const settled = () => {
    clearAnswer(ask.id);
    onAnswered();
    turnTo(next);
  };
  const onAnswer = (given: AskAnswer) => {
    for (const each of [answer, resolve, start]) each.reset();
    const act = typeof given.answer === "number" ? ask.answers[given.answer]?.act : undefined;
    if (act === "go_on") start.mutate({});
    else if (isFact && action) afterwards(resolve.mutateAsync({ actionId: action.id, happened: act === "happened" }), settled);
    else afterwards(answer.mutateAsync({ askId: ask.id, ...given }), settled);
  };
  const place = ask.spots.findIndex((spot) => isFindable(job, spot));
  const elsewhere = ask.spots.filter((spot) => !isFindable(job, spot)).map(placeWords).filter(Boolean);
  const key = `ask${digest.asks.indexOf(ask)}.${place}`;
  const waitsFor = mayAnswer(ask, mayAct) ? null : ask.may_answer.length > 0 ? ask.may_answer : job.may_answer;
  const isLetter = action !== undefined && ask.answers.length === 0;
  return (
    <>
      <Heading aside={open.length > 1 || digest.asks.length > 1 ? <Count ask={ask} onNext={open.length > 1 ? () => turnTo(next) : undefined} /> : null}>{ask.text}</Heading>
      <Ask
        ask={ask}
        waitsFor={waitsFor}
        busy={answer.isPending || resolve.isPending || start.isPending}
        repeats={job.standing_id !== null}
        ownWords={!isLetter && !isFact}
        onAnswer={onAnswer}
        onPoint={(at) => point(at === null ? null : (ask.answers[at] ?? null))}
        under={
          <>
            {isLetter && (
              <Link to="/jobs/$id/approve/$actionId" params={{ id: job.id, actionId: action.id }}>
                Read it and decide
              </Link>
            )}
            {place >= 0 && <TextButton onClick={() => show(key, ask.spots[place]!)}>Show where</TextButton>}
            {hasList && <TextButton onClick={() => turnTo(toList)}>What Dobby still has to do</TextButton>}
            {elsewhere.length > 0 && (
              <span className="quiet">
                Where: <bdi>{elsewhere.join("; ")}</bdi>
              </span>
            )}
            {waitsFor === null && isFact && <span className="quiet">{leaveItOpen}</span>}
            {waitsFor === null && !isLetter && !isAtOnce && <span className="quiet wide-only">You can undo your answer.</span>}
          </>
        }
      />
    </>
  );
}

export function Heading({ aside, children }: { aside?: ReactNode; children: ReactNode }) {
  return (
    <div className={styles.top}>
      <h2 data-turn tabIndex={-1} dir="auto">
        {children}
      </h2>
      {aside}
    </div>
  );
}

/** So many questions are asked at once. The others wait until these are through. */
const AT_ONCE = 5;

function Count({ ask, onNext }: { ask: Question; onNext: (() => void) | undefined }) {
  const { digest } = useDeciding();
  const at = digest.asks.indexOf(ask);
  const batch = Math.floor(at / AT_ONCE);
  const size = Math.min(AT_ONCE, digest.asks.length - batch * AT_ONCE);
  return (
    <span className={styles.count}>
      {batch > 0 && `${numberWord(size)} more: `}
      {`${(at % AT_ONCE) + 1} of ${size}`}
      {onNext && <TextButton onClick={onNext}>Next</TextButton>}
    </span>
  );
}

/** In an earlier round: what was asked and what somebody said, and what was still open when it ended. */
function DecidedThen() {
  const { digest } = useDeciding();
  if (digest.asks.length + digest.still_to_do.length === 0) return null;
  return (
    <section className={styles.block} aria-label="What was open then">
      {digest.asks.length > 0 && (
        <dl className={styles.then}>
          {digest.asks.map((ask) => (
            <div key={ask.id}>
              <dt dir="auto">{ask.text}</dt>
              <dd className={ask.given ? "ink" : "quiet"} dir="auto">
                {ask.given ? givenWords(ask) : "Nobody answered this."}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {digest.still_to_do.length > 0 && (
        <>
          <h2 className={styles.lesser}>What was still open</h2>
          <ToDo />
        </>
      )}
    </section>
  );
}

