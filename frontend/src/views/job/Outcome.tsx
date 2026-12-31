import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import type { Action, Claim, Gap, Guess } from "@/api/contract";
import { useRerunCheck } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { count, durationInFull } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { numberWord, phrase } from "@/lib/words";
import { isGuess } from "./brief/standing";
import { GapList, IdleGaps } from "./GapList";
import { sortGaps } from "./gaps";
import styles from "./Outcome.module.css";
import { FinishButton } from "./limits/Verbs";
import { useProof } from "./proof";

/** Above the sheet: how a finished job came out, or what holds up one that is not finished. */
export function OutcomeOrNotice() {
  const { job, ended } = useProof();
  if (ended) return <Outcome />;
  if (job.stall) return <Stalled />;
  return job.time.unlikely_to_fit ? <Notice title="This may not fit in the time it has">{<p>{job.time.unlikely_to_fit}</p>}</Notice> : null;
}

/** One change by hand puts every check of a file out of date. That is one thing to do, and not twenty. */
function Unmade({ gaps }: { gaps: readonly Gap[] }) {
  const { job, mayAct } = useProof();
  const rerun = useRerunCheck(job.id);
  const first = gaps[0]!.check_id;
  const again = gaps.every((gap) => job.checks.find((check) => check.id === gap.check_id)?.status === "stale");
  const made = gaps.reduce((sum, { also }) => sum + 1 + also.length, 0);
  const them = count(made, "check");
  return (
    <div className={styles.unmade}>
      <p>
        {again
          ? `Something changed after ${them} had been made, so ${made === 1 ? "it no longer counts" : "they no longer count"}.`
          : `${them} ${made === 1 ? "has" : "have"} still to be made.`}
      </p>
      {/* The job goes back to its checks for any one of them, and makes all that are due. */}
      {mayAct && first !== null && (
        <Button busy={rerun.isPending} onClick={() => rerun.mutate(first)}>
          {again ? "Check it again" : "Make the checks"}
        </Button>
      )}
      {rerun.error && <Problem error={rerun.error} />}
      <details>
        <summary>{gaps.length === 1 ? "Which one" : "Which ones"}</summary>
        <GapList gaps={gaps} acts={false} />
      </details>
    </div>
  );
}

const STAMPED = new Set(["Complete", "Stopped before it was finished"]);

function Outcome() {
  const { job } = useProof();
  const isPhone = useIsPhone();
  const { outcome } = job;
  if (!outcome) return null;
  const { found, unmade, idle } = sortGaps(job);
  const contradicted = job.claims.filter((claim) => claim.evidence.some((passage) => passage.support === "contradicted"));
  const isComplete = outcome.status === "complete";
  return (
    <section className={styles.outcome} aria-label="How it came out">
      {/* Where nobody found better words, the stamp has said it already. */}
      {!STAMPED.has(outcome.headline) && <h2>{outcome.headline}</h2>}
      {isComplete && <Told />}
      <Sent actions={job.actions.filter((action) => outcome.sent.includes(action.id))} />
      {found.length > 0 && <GapList gaps={found} headline={outcome.headline} />}
      <IdleGaps gaps={idle} />
      {/* Nobody waits for the checks of a job that was stopped, and the server would not make them. */}
      {unmade.length > 0 && job.status !== "cancelled" && <Unmade gaps={unmade} />}
      {!isComplete && <Told />}
      {contradicted.length > 0 && <Contradicted claims={contradicted} />}
      <Assumed hasBrief={!isPhone} />
      <Particulars />
    </section>
  );
}

/** What Dobby said to its result: the cause of a fault that it repaired, or what stood in its way. */
export function Told() {
  const { outcome, deliverables } = useProof().job;
  if (!outcome?.said) return null;
  // Of a repair the reviewers have read the cause. Nobody has held anything else against the work.
  return <p>{deliverables.some(({ repairs }) => repairs) ? outcome.said : `Dobby says: ${outcome.said}`}</p>;
}

/** What holds for this result and not for every one like it. That stands behind *Not tried*. */
export function Particulars() {
  const { outcome } = useProof().job;
  if (!outcome) return null;
  // The same guesses come as sentences too, for those who read the outcome elsewhere.
  const told = [...outcome.disclosures.filter((each) => outcome.guesses.length === 0 || !each.startsWith("Dobby assumed")), ...outcome.not_tried];
  if (told.length === 0) return null;
  return (
    <ul className={`${styles.facts} quiet small`}>
      {told.map((each) => (
        <li key={each}>{each}</li>
      ))}
    </ul>
  );
}

/** What has left Dobby and cannot be taken back. */
function Sent({ actions }: { actions: readonly Action[] }) {
  const { job } = useProof();
  if (actions.length === 0) return null;
  const to = (action: Action) => ({ to: "/jobs/$id/approve/$actionId", params: { id: job.id, actionId: action.id } }) as const;
  return (
    <p>
      {sentWords(actions)}{" "}
      {actions.length === 1 ? (
        <Link {...to(actions[0]!)}>Open</Link>
      ) : (
        <Popover trigger={<TextButton>Open</TextButton>} title="What was done outside Dobby">
          <ul className={styles.sent}>
            {actions.map((action) => (
              <li key={action.id}>
                <Link {...to(action)}>{action.title}</Link>
              </li>
            ))}
          </ul>
        </Popover>
      )}
    </p>
  );
}

/** "Sent to two people." What is not a message is named by its title. */
export function sentWords(actions: readonly Pick<Action, "verb" | "title" | "destination">[]): string {
  if (actions.some(({ verb }) => verb !== "share")) {
    return actions.length === 1 ? `Done: ${phrase(actions[0]!.title)}.` : `${numberWord(actions.length)} things were done outside Dobby.`;
  }
  const people = new Set(actions.flatMap(({ destination }) => destination.split(/[,;]\s*/)));
  return people.size === 1 ? `Sent to ${[...people][0]}.` : `Sent to ${numberWord(people.size).toLowerCase()} people.`;
}

function Contradicted({ claims }: { claims: readonly Claim[] }) {
  const { go, open } = useProof();
  return (
    <ul className={styles.gaps}>
      {claims.map((claim) => (
        <li key={claim.id}>
          <p>{`A source contradicts statement ${claim.number}: “${phrase(claim.text)}”.`}</p>
          <p>
            <TextButton
              onClick={() => {
                go({ claim: claim.number, check: undefined });
                open("evidence");
              }}
            >
              See why
            </TextButton>
          </p>
        </li>
      ))}
    </ul>
  );
}

/**
 * What the result rests on and nobody has confirmed. Each can be put right by itself. One in a line
 * of the brief stands there. Where no brief is in view, one that changes something stands here.
 */
export function Assumed({ hasBrief }: { hasBrief: boolean }) {
  const { job, mayAct, instruct, go } = useProof();
  // How much something counts is put right on the sheet of the choice, at once and for nothing.
  const correct = (guess: Guess) => {
    const choice = job.choices.find(({ question_id: asked }) => asked !== null && asked === guess.question_id);
    if (choice) go({ choice: choice.id });
    else instruct({ passage: guess.text, ...(guess.clause_id && { clauseId: guess.clause_id }) });
  };
  // A later guess about a line has other words than the line, and those stand nowhere else.
  const isInLine = ({ clause_id: id, text }: Guess) => job.brief.clauses.some((clause) => clause.id === id && clause.active && isGuess(clause) && unended(clause.text) === unended(text));
  const guesses = job.outcome?.guesses.filter((guess) => !isInLine(guess) || (!hasBrief && guess.changes !== "little")) ?? [];
  if (guesses.length === 0) return null;
  return (
    <ul className={styles.gaps} aria-label="What Dobby assumed">
      {guesses.map((guess) => (
        <li key={guess.ref}>
          <p className="pencil">{`Dobby assumed: ${guess.text}`}</p>
          <p className="quiet">
            {guess.why}{" "}
            {mayAct && (
              <TextButton onClick={() => correct(guess)}>Correct it</TextButton>
            )}
          </p>
        </li>
      ))}
    </ul>
  );
}

const unended = (words: string): string => words.trim().replace(/\.$/, "");

function Notice({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.notice} aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function Stalled() {
  const { stall } = useProof().job;
  const now = useNow();
  if (!stall) return null;
  return (
    <Notice title={`Nothing new for ${durationInFull(Math.max(1, Math.round((now - Date.parse(stall.since)) / 60_000)))}`}>
      <p>
        {stall.obstacle} {stall.response}
      </p>
      <FinishButton />
    </Notice>
  );
}
