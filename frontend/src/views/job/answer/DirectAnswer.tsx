import { Link } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import type { Claim } from "@/api/contract";
import { useDeliverableContent } from "@/api/deliverables";
import { Button, ButtonLink } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Manuscript } from "@/components/Manuscript";
import { Sheet } from "@/components/Sheet";
import { Stamp } from "@/components/Stamp";
import { claimsOf } from "@/lib/clauses";
import { copyText } from "@/lib/clipboard";
import { formatMoney } from "@/lib/money";
import { count, duration } from "@/lib/time";
import { ClaimNote } from "../evidence/ClaimNote";
import noteStyles from "../evidence/Evidence.module.css";
import { GapList } from "../GapList";
import { DeleteJob } from "../limits/DeleteJob";
import { Verbs } from "../limits/Verbs";
import { useProof } from "../proof";
import { withSources } from "./copy";
import styles from "./DirectAnswer.module.css";

/** An answer of more characters than this is read as text, and not at a glance. */
const LONG = 260;

/** A small question gets a small answer: one slip of white, its evidence, and how it was decided. */
export function DirectAnswer() {
  const { job, search, go, mayAct } = useProof();
  const answer = job.deliverables.find((each) => each.current_version > 0)!;
  const content = useDeliverableContent(job.id, answer.id, answer.current_version);
  const claims = useMemo(() => claimsOf(answer, content.data, job.claims), [answer, content.data, job.claims]);
  const current = search.claim ?? claims[0]?.number ?? null;
  const show = (claim: number) => go({ claim });
  const { outcome, spend } = job;
  const seconds = job.time.working_seconds;
  const took = seconds < 90 ? count(seconds, "second") : duration(seconds);
  return (
    <div className={styles.answer}>
      <h1 className="ink">{job.request}</h1>
      <div className={styles.slip}>
        <Loaded query={content} reading="Reading the answer">
          {({ text, marks }) => (
            <Sheet className={styles.paper} data-long={(text ?? "").length > LONG || undefined}>
              <Manuscript text={text ?? ""} marks={marks} claims={claims} currentClaim={current} onClaim={show} />
            </Sheet>
          )}
        </Loaded>
      </div>
      {claims.length > 0 && (
        <section className={styles.evidence} aria-label="Evidence">
          <h2 className="visually-hidden">Evidence</h2>
          {claims.map((claim) => (
            <article key={claim.id} className={noteStyles.note} data-current={claim.number === current || undefined}>
              <ClaimNote claim={claim} current={claim.number === current} changeable={false} onSelect={() => show(claim.number)} />
            </article>
          ))}
        </section>
      )}
      <div className={styles.after}>
        <div className={styles.decided}>
          <p>
            <Stamp job={job} />
          </p>
          <div>
            {outcome?.summary && <p>{outcome.summary}</p>}
            <p className="quiet">
              {`It took ${took} and ${formatMoney(spend.spent_usd)}. `}
              <Link to="/jobs/$id/replay" params={{ id: job.id }}>
                Replay
              </Link>
            </p>
          </div>
        </div>
        {outcome && outcome.gaps.length > 0 && <GapList gaps={outcome.gaps} />}
        {outcome?.disclosures.map((each) => (
          <p key={each}>{each}</p>
        ))}
        <div className={styles.acts}>
          {content.data && <Copy text={content.data.text ?? ""} claims={claims} />}
          {mayAct && (
            <ButtonLink to="/new" search={{ from: job.id }}>
              Turn into a job
            </ButtonLink>
          )}
          {mayAct && <DeleteJob />}
        </div>
        <Verbs again={false} />
      </div>
    </div>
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
