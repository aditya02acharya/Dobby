import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useEffect, useRef, useState } from "react";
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
import { useIsPhone } from "@/lib/useMediaQuery";
import { list } from "@/lib/words";
import { isGuess } from "../brief/standing";
import { FoundSoFar } from "../bench/FoundSoFar";
import { useDeciding } from "../digest/deciding";
import { Looks, useBeside, useBesideName } from "../digest/Looks";
import { isInText } from "../digest/plain";
import { askForProof, useProof } from "../proof";
import { whyThen } from "../rounds/asItWas";
import { CheckActs } from "./CheckActs";
import { Grounds } from "./Grounds";
import { Passage } from "./Passage";
import { Proofs } from "./Proofs";
import { Sources } from "./Sources";
import { besides, standsOn } from "./standsOn";
import { nothing, targetOf } from "./targets";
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
    const guess = [...job.guesses, ...(job.outcome?.guesses ?? []), ...(job.if_stopped_now?.guesses ?? [])].find((each) => each.ref === why);
    return { ref: why, title: guess?.text ?? job.actions.find((each) => each.id === why)?.title ?? "", assumed: guess !== undefined };
  }
  const check = job.checks.find((each) => each.id === checkId);
  if (check) return { ref: check.id, title: check.name, check };
  const claim = job.claims.find((each) => each.number === number);
  if (claim) return { ref: `c${claim.number}`, title: claim.text, claim };
  const line = job.brief.clauses.find((each) => each.id === clauseId);
  return line ? { ref: `l${line.number}`, title: line.text, assumed: isGuess(line) } : null;
}

export interface WhyProps {
  narrow: boolean;
  beside?: ReactNode;
}

/** The right margin: why the thing that is chosen is as it is, or else what to compare and where to look. */
export function Why({ narrow, beside }: WhyProps) {
  const { job, search, go, open } = useProof();
  const { at } = useDeciding();
  const isPhone = useIsPhone();
  const { looks, found } = useBeside();
  const name = useBesideName();
  const chosen = chosenIn(job, search);
  const total = job.sources.length;
  const listing = !chosen && total > 0 && (narrow || search.panel === "evidence");
  const isOpened = chosen !== null || search.panel === "evidence";
  const margin = useRef<HTMLDivElement>(null);
  const ref = chosen?.ref;
  const seen = useRef(ref);
  // What was pressed in here is gone once it is what is selected. The keyboard stays in the column.
  useEffect(() => {
    if (seen.current === ref) return;
    seen.current = ref;
    if (document.activeElement === document.body) margin.current?.closest("section")?.focus({ preventScroll: true });
  }, [ref]);
  return (
    <Panel
      title={chosen || looks === 0 ? <span className={chosen || isPhone ? undefined : "visually-hidden"}>{chosen || !isPhone ? "Why" : name || "Why"}</span> : "Look at"}
      aside={
        isOpened ? (
          <TextButton className={`${styles.close} wide-only`} onClick={() => go({ ...nothing, panel: undefined })}>
            {at && chosen ? "Back to the question" : "Close"}
          </TextButton>
        ) : (
          total > 0 && (
            <TextButton className={styles.close} onClick={() => go({ panel: "evidence" })}>
              {count(total, "source")}
            </TextButton>
          )
        )
      }
      open={search.panel === "evidence"}
      onClose={() => open(undefined)}
      className={styles.why}
    >
      <div ref={margin} className={styles.margin}>
        {chosen ? (
          <Answer key={chosen.ref} chosen={chosen} />
        ) : (
          <>
            {found && <FoundSoFar />}
            <Looks />
            {beside}
          </>
        )}
        {listing && (
          <section aria-label="Sources">
            <h3 className={styles.part}>What it has read</h3>
            <Sources />
          </section>
        )}
      </div>
    </Panel>
  );
}

/** Four rows, from the records of the job and never from a model. Above them, what a conclusion falls with. */
export function Answer({ chosen }: { chosen: Chosen }) {
  const { job, earlier, search } = useProof();
  const { isPlain } = useDeciding();
  const why = useWhy(job.id, earlier ? undefined : chosen.ref);
  const models = useModels().data;
  // It stands under the words already, where the work tells it.
  const trouble = chosen.claim && !(isPlain && isInText(job, chosen.claim)) && speaks(chosen.claim);
  const grounds = chosen.claim ? standsOn(job, chosen.claim) : null;
  const rows = (record: WhyRecord) => <Rows why={grounds ? besides(record, grounds) : record} assumed={chosen.assumed} />;
  return (
    <section className={styles.answer} aria-label="Why it is so">
      {(chosen.title || why.data) && <h3>{chosen.title || why.data?.title}</h3>}
      {trouble && <p>{trouble}</p>}
      {chosen.claim?.warnings.map((warning) => (
        <p key={warning}>{warning}</p>
      ))}
      {grounds && <Grounds grounds={grounds} />}
      {earlier ? (
        rows(whyThen(job, chosen, search.clause, (model) => modelName(model, models)))
      ) : (
        <Loaded query={why} reading="Reading the record">
          {rows}
        </Loaded>
      )}
      {chosen.claim && <AlsoIn claim={chosen.claim} />}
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

/** "Closes when the check has run." Some records start with these words already. */
export function closesWhen(resolution: string): string {
  const words = resolution.trim();
  if (!words) return "";
  const whole = /^closes when\b/i.test(words) ? words : `Closes when ${words.replace(/^[A-Z](?=[a-z])/, (first) => first.toLowerCase())}`;
  return /[.!?…]$/.test(whole) ? whole : `${whole}.`;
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
