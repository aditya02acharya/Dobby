import { Link } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import type { Claim, Deliverable, JobDetail, KeptUsed } from "@/api/contract";
import { useDeliverableContent, useHasSite } from "@/api/deliverables";
import { useSession } from "@/api/session";
import { Button, TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Manuscript } from "@/components/Manuscript";
import { Popover } from "@/components/Popover";
import { Sheet } from "@/components/Sheet";
import { Stamp } from "@/components/Stamp";
import { answersIn, claimsOf } from "@/lib/clauses";
import { copyText } from "@/lib/clipboard";
import { speaks } from "@/lib/speaks";
import { useIsPhone } from "@/lib/useMediaQuery";
import { list } from "@/lib/words";
import { Taking } from "../bench/Tools";
import { Instruct } from "../brief/Instruct";
import { keptWords } from "../brief/standing";
import { Decide } from "../digest/Decide";
import { useDeciding } from "../digest/deciding";
import { Looks, useBeside } from "../digest/Looks";
import { TheLine } from "../JobHead";
import { AllChecks } from "../limits/AllChecks";
import { Ended } from "../limits/Ended";
import { DeleteJob } from "../limits/DeleteJob";
import { Verbs } from "../limits/Verbs";
import { placesIn } from "../digest/spots";
import { useProof } from "../proof";
import { Rounds } from "../rounds/Rounds";
import { Drawn } from "../sheet/Drawn";
import { originalOf, shapesOf } from "../sheet/shape";
import { Suggested } from "../Suggested";
import { Answer, chosenIn } from "../why/Why";
import { hasWordsToSend, withSources } from "./copy";
import styles from "./DirectAnswer.module.css";

/** An answer of more characters than this is read as text, and not at a glance. */
const LONG = 260;

/** The one file that answers a small question, whatever it is. With several of them, each needs its tab. */
export function answerOf({ mode, deliverables }: JobDetail): Deliverable | null {
  const made = deliverables.filter((each) => each.current_version > 0 && !originalOf(each, deliverables));
  return mode === "direct" && made.length === 1 ? made[0]! : null;
}

/** A small question gets a small answer: one slip of white, or the thing itself, why it is so, and a way to go on. */
export function DirectAnswer({ answer, asked }: { answer: Deliverable; asked: number }) {
  const { job, search, go, open, mayAct } = useProof();
  const isPhone = useIsPhone();
  const me = useSession().data?.person?.name;
  const content = useDeliverableContent(job.id, answer.id, answer.current_version);
  const hasSite = useHasSite(job.id, answer.id, answer.current_version, answer.media_type === "application/zip");
  const version = answer.versions.find(({ number }) => number === answer.current_version);
  const [shape] = shapesOf(answer, version, content.data, hasSite.data !== false && !hasSite.error);
  const claims = useMemo(() => claimsOf(answer, content.data, job.claims), [answer, content.data, job.claims]);
  // The answer is short, so what it rests on stands beside it from the start.
  const first = claims[0];
  const chosen = chosenIn(job, search) ?? (first && { ref: `c${first.number}`, title: first.text, claim: first });
  const current = chosen?.claim;
  const { digest, isPlain, looks } = useDeciding();
  const beside = useBeside();
  const hasLooks = beside.looks + beside.minor > 0;
  const spots = placesIn(digest, { deliverable_id: answer.id, version: answer.current_version }).flatMap(({ key, spot: { text_start: start, text_end: end } }) => (start !== null && end !== null ? [{ key, start, end }] : []));
  return (
    <div className={styles.answer} data-shape={content.data && shape} data-alone={(!chosen && !hasLooks) || undefined}>
      <h1 className="ink">{job.request}</h1>
      <div className={styles.slip}>
        {job.status !== "complete" && (
          <div className={styles.open}>
            <Stamp job={job} />
            <TheLine />
          </div>
        )}
        <Decide />
        {answer.beside && (
          <p className={styles.beside} dir="auto">
            {answer.beside}
          </p>
        )}
        <Loaded query={content} reading="Reading the answer">
          {(read) =>
            shape === "text" ? (
              <Sheet className={styles.paper} data-long={(read.text ?? "").length > LONG || undefined}>
                <Manuscript text={read.text ?? ""} marks={read.marks} claims={claims} currentClaim={current?.number ?? null} onClaim={(claim) => go({ claim })} spots={spots} looks={looks} {...(isPlain && { says: speaks })} />
              </Sheet>
            ) : (
              <Drawn shape={shape!} deliverable={answer} content={read} claims={claims} answers={answersIn(read, job)} />
            )
          }
        </Loaded>
      </div>
      {(chosen || hasLooks) && (
        <div className={styles.why}>
          <h2>Why</h2>
          {chosen && <Answer key={chosen.ref} chosen={chosen} />}
          <Looks />
        </div>
      )}
      <div className={styles.after}>
        {job.kept_used.length > 0 && <p className="quiet small">{writtenWith(job.kept_used, me)}</p>}
        <div className={styles.acts}>
          <div className={styles.take}>
            {content.data && (shape === "text" ? <TakeWords answer={answer} text={content.data.text ?? ""} claims={claims} /> : <Taking deliverable={answer} version={answer.current_version} button="usual" />)}
          </div>
          <Verbs />
        </div>
        <Suggested />
        {mayAct && isPhone && <Button onClick={() => open("instruct")}>Go on with this job</Button>}
        {mayAct && <Instruct asked={asked} />}
        <Rounds />
        <Popover trigger={<TextButton className="small">Details</TextButton>} title="This answer">
          {(close) => (
            <div className={styles.more}>
              <Ended />
              <AllChecks onGo={close} />
              {mayAct && (
                <Link to="/new" search={{ from: job.id }}>
                  Start another like it
                </Link>
              )}
              {mayAct && <DeleteJob />}
            </div>
          )}
        </Popover>
      </div>
    </div>
  );
}

/** A short answer has no brief in which the sentences would stand. */
const writtenWith = (used: readonly KeptUsed[], me: string | undefined): string =>
  `Dobby went by ${list([...new Set(used.map(({ by }) => keptWords(by, me)))])}: ${used.map(({ text }) => `“${text}”`).join(" ")}`;

/** Words are copied, and a file that holds them can be had as well. A letter in them has a button of its own, and one for all would take what is said about it along. */
function TakeWords({ answer, text, claims }: { answer: Deliverable; text: string; claims: readonly Claim[] }) {
  return (
    <>
      {answer.used !== "here" && <Taking deliverable={answer} version={answer.current_version} button="usual" />}
      {!hasWordsToSend(text) && <Copy text={text} claims={claims} />}
    </>
  );
}

function Copy({ text, claims }: { text: string; claims: readonly Claim[] }) {
  const { job } = useProof();
  const [state, setState] = useState<"ready" | "copied" | "refused">("ready");
  const copy = async () => setState((await copyText(withSources(text, claims, job.sources))) ? "copied" : "refused");
  return (
    <>
      <Button onClick={() => void copy()}>{state === "copied" ? "Copied" : claims.length > 0 ? "Copy with its source" : "Copy"}</Button>
      {state === "refused" && <p role="alert">Your browser did not allow copying. Select the words instead.</p>}
    </>
  );
}
