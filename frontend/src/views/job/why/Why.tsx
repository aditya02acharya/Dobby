import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { useSendCommand } from "@/api/commands";
import type { Check, Claim, JobDetail, Why as WhyRecord } from "@/api/contract";
import { useModels } from "@/api/setup";
import { useWhy } from "@/api/why";
import type { JobSearch } from "@/app/search";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Panel } from "@/components/Panel";
import { When } from "@/components/When";
import { modelName } from "@/lib/models";
import { speaks } from "@/lib/speaks";
import { count } from "@/lib/time";
import { list } from "@/lib/words";
import { isGuess } from "../brief/standing";
import { Assistants } from "../assistants/Assistants";
import { askForProof, useProof } from "../proof";
import { whyThen } from "../rounds/asItWas";
import { closesWhen } from "../gaps";
import { CheckActs } from "./CheckActs";
import { Disagreement } from "./Conflicts";
import { Passage } from "./Passage";
import { Proofs } from "./Proofs";
import { Sources } from "./Sources";
import type { SpeakingProps } from "./Speaking";
import { Speaking, spokenCount } from "./Speaking";
import styles from "./Why.module.css";

/** What is selected, as `GET /jobs/{id}/why/{ref}` names it, with its own record where the job has one. */
export interface Chosen {
  ref: string;
  title: string;
  claim?: Claim;
  check?: Check;
  /** Dobby supplied it, and nobody has confirmed it. */
  assumed?: boolean;
}

export function chosenIn(job: JobDetail, { why, check: checkId, claim: number, clause: clauseId }: JobSearch): Chosen | null {
  if (why !== undefined) {
    const guess = [...(job.outcome?.guesses ?? []), ...(job.if_stopped_now?.guesses ?? [])].find((each) => each.ref === why);
    return { ref: why, title: guess?.text ?? job.actions.find((each) => each.id === why)?.title ?? "", assumed: guess !== undefined };
  }
  const check = job.checks.find((each) => each.id === checkId);
  if (check) return { ref: check.id, title: check.name, check };
  const claim = job.claims.find((each) => each.number === number);
  if (claim) return { ref: `c${claim.number}`, title: claim.text, claim };
  const line = job.brief.clauses.find((each) => each.id === clauseId);
  return line ? { ref: `l${line.number}`, title: line.text, assumed: isGuess(line) } : null;
}

/** Nothing selected. */
const nothing: JobSearch = { why: undefined, check: undefined, claim: undefined, clause: undefined };

export interface WhyProps {
  spoken: SpeakingProps;
  /** Statements of which the column beside this says already what is wrong with them. */
  saidBeside?: (claim: Claim) => boolean;
  narrow: boolean;
  beside?: ReactNode;
}

/** The right margin: why the thing that is selected is as it is, and what somebody has to know without asking. */
export function Why({ spoken, saidBeside, narrow, beside }: WhyProps) {
  const { job, search, go, open } = useProof();
  const [listing, setListing] = useState(false);
  const chosen = chosenIn(job, search);
  const found = useFound(chosen !== null);
  // What is selected is explained above the others, and not listed once more.
  const others = {
    ...spoken,
    claims: spoken.claims.filter((claim) => claim.id !== chosen?.claim?.id),
    checks: spoken.checks.filter((check) => check.id !== chosen?.check?.id),
  };
  const close = () => {
    setListing(false);
    go({ ...nothing, panel: undefined });
  };
  const total = job.sources.length;
  return (
    <Panel
      title="Why"
      aside={
        chosen || listing || narrow ? (
          <TextButton className={`${styles.close} wide-only`} onClick={close}>
            Close
          </TextButton>
        ) : (
          total > 0 && <TextButton onClick={() => setListing(true)}>{count(total, "source")}</TextButton>
        )
      }
      open={search.panel === "evidence"}
      onClose={() => open(undefined)}
      className={styles.why}
    >
      <div className={styles.margin}>
        {chosen && <Answer key={chosen.ref} chosen={chosen} said={chosen.claim !== undefined && saidBeside?.(chosen.claim)} />}
        {!chosen && <Assistants />}
        {spokenCount(others) > 0 && <Speaking {...others} />}
        {!chosen && !found && <p className="quiet small">Select a statement, a line or a figure to see why it is so.</p>}
        {!chosen && beside}
        {(listing || (narrow && !chosen)) && total > 0 && (
          <section aria-label="Sources">
            <h3 className={styles.part}>What it has read</h3>
            <Sources />
          </section>
        )}
      </div>
    </Panel>
  );
}

const FOUND = "dobby-why";

/** Whether this person has selected something here before. Then they need no hint. */
function useFound(selected: boolean): boolean {
  const [found] = useState(() => {
    try {
      return localStorage.getItem(FOUND) !== null;
    } catch {
      return false; // storage can be blocked, and then the hint stays
    }
  });
  useEffect(() => {
    if (!selected) return;
    try {
      localStorage.setItem(FOUND, "1");
    } catch {
      // as above
    }
  }, [selected]);
  return found;
}

/** Four rows, from the records of the job and never from a model. `said`: what is wrong with it stands in the text already. */
export function Answer({ chosen, said = false }: { chosen: Chosen; said?: boolean | undefined }) {
  const { job, earlier, search } = useProof();
  const why = useWhy(job.id, earlier ? undefined : chosen.ref);
  const models = useModels().data;
  const trouble = chosen.claim && !said && speaks(chosen.claim);
  return (
    <section className={styles.answer} aria-label="Why it is so">
      {(chosen.title || why.data) && <h3>{chosen.title || why.data?.title}</h3>}
      {trouble && <p>{trouble}</p>}
      {chosen.claim?.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
      {earlier ? (
        <Rows why={whyThen(job, chosen, search.clause, (model) => modelName(model, models))} assumed={chosen.assumed} />
      ) : (
        <Loaded query={why} reading="Reading the record">
          {(record) => <Rows why={record} assumed={chosen.assumed} />}
        </Loaded>
      )}
      {chosen.claim && <AlsoIn claim={chosen.claim} />}
      {chosen.claim && <Disagreement claim={chosen.claim} />}
      <Acts chosen={chosen} openRef={why.data?.open_ref ?? ""} />
    </section>
  );
}

export function Rows({ why, assumed = false }: { why: WhyRecord; assumed?: boolean | undefined }) {
  return (
    <dl className={styles.rows}>
      <div>
        <dt>By</dt>
        <dd>
          <span className={assumed ? "pencil" : undefined}>{why.by}</span>
          {why.at && (
            <>
              , <When at={why.at} />
            </>
          )}
        </dd>
      </div>
      {why.rests_on.length > 0 && (
        <div>
          <dt>Rests on</dt>
          <dd className={styles.rests}>
            {why.rests_on.map((rest) => (
              <Rest key={`${rest.ref} ${rest.evidence_id} ${rest.text}`} rest={rest} />
            ))}
          </dd>
        </div>
      )}
      <div>
        <dt>Checked</dt>
        <dd>{why.checked}</dd>
      </div>
      {why.if_wrong && (
        <div>
          <dt>If wrong</dt>
          <dd>{why.if_wrong}</dd>
        </div>
      )}
    </dl>
  );
}

function Rest({ rest }: { rest: WhyRecord["rests_on"][number] }) {
  const { job, go } = useProof();
  const passage = job.claims.flatMap((claim) => claim.evidence).find((each) => each.id === rest.evidence_id);
  if (passage) return <Passage passage={passage} />;
  const target = rest.source_id ? { source: rest.source_id } : targetOf(rest.ref);
  return (
    <p className={rest.guess ? "pencil" : undefined}>{target ? <TextButton onClick={() => go(target)}>{rest.text}</TextButton> : rest.text}</p>
  );
}

/** What to select so that *Why* explains this one. */
function targetOf(ref: string): JobSearch | null {
  if (ref === "") return null;
  const statement = /^c(\d+)$/.exec(ref);
  return statement ? { ...nothing, claim: Number(statement[1]) } : { ...nothing, why: ref };
}

/** A figure that stands in several files. When it changes, Dobby has to see to all of them. */
function AlsoIn({ claim }: { claim: Claim }) {
  const { job, search } = useProof();
  const files = job.facts.filter((fact) => fact.claim_id === claim.id).flatMap((fact) => fact.deliverable_ids);
  const titles = job.deliverables.filter((each) => files.includes(each.id) && each.id !== search.deliverable).map((each) => each.title);
  if (new Set(files).size < 2) return null;
  return <p>{`The same figure is used in ${list(titles)}.`}</p>;
}

function Acts({ chosen: { ref, title, claim, check }, openRef }: { chosen: Chosen; openRef: string }) {
  const { job, search, ended, mayAct, instruct } = useProof();
  const ask = useSendCommand(job.id);
  const [proof, setProof] = useState(false);
  const deliverableId = search.deliverable ?? claim?.deliverable_ids[0] ?? job.deliverables[0]?.id;
  const gaps = (job.outcome ?? job.if_stopped_now)?.gaps;
  const resolution = check && gaps?.find((gap) => gap.check_id === check.id || gap.also.includes(check.id))?.resolution;
  const guess = /^p\d+$/.test(ref);
  const line = guess ? job.questions.find((each) => `p${each.number}` === ref)?.clause_id : null;
  return (
    <>
      <div className={styles.acts}>
        {check && check.proofs.length > 0 && (
          <TextButton aria-expanded={proof} onClick={() => setProof(!proof)}>
            {proof ? "Close the proof" : "Open"}
          </TextButton>
        )}
        {!check && <OpenRef to={openRef} />}
        {mayAct && (claim || guess) && (
          <TextButton onClick={() => instruct({ passage: title, ...(claim && deliverableId && { deliverableId }), ...(line && { clauseId: line }) })}>
            Correct it
          </TextButton>
        )}
        {mayAct && claim && (
          <TextButton disabled={ask.isPending} onClick={() => ask.mutate(askForProof(claim.text, deliverableId, ended))}>
            Ask for proof
          </TextButton>
        )}
      </div>
      {check && proof && <Proofs check={check} />}
      {resolution && <p className="quiet small">{closesWhen(resolution)}</p>}
      {check && <CheckActs check={check} />}
    </>
  );
}

/** Where the whole of it can be seen: a source, an action, a file or a moment of the record. */
export function OpenRef({ to }: { to: string }) {
  const { job, go } = useProof();
  const moment = /^e(\d+)$/.exec(to);
  if (moment) {
    return (
      <Link to="/jobs/$id/replay" params={{ id: job.id }} search={{ at: Number(moment[1]) }}>
        Open
      </Link>
    );
  }
  if (job.actions.some((each) => each.id === to)) {
    return (
      <Link to="/jobs/$id/approve/$actionId" params={{ id: job.id, actionId: to }}>
        Open
      </Link>
    );
  }
  const source = job.sources.some((each) => each.id === to) ? to : job.claims.flatMap((each) => each.evidence).find((each) => each.id === to)?.source_id;
  if (source) return <TextButton onClick={() => go({ source })}>Open</TextButton>;
  if (job.deliverables.some((each) => each.id === to)) return <TextButton onClick={() => go({ ...nothing, deliverable: to })}>Open</TextButton>;
  return job.checks.some((each) => each.id === to) ? <TextButton onClick={() => go({ ...nothing, check: to })}>Open</TextButton> : null;
}
