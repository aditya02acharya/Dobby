import { Link } from "@tanstack/react-router";
import { useState } from "react";
import type { Verb } from "@/api/contract";
import { useLimitsProblem, useSpend } from "@/api/jobs";
import { useModels } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { Gauge } from "@/components/Gauge";
import { Panel } from "@/components/Panel";
import { Problem } from "@/components/Said";
import { modelName } from "@/lib/models";
import { permissionSetBy, setBy, sourceRuleWords, verbList, VERBS } from "@/lib/limits";
import { formatMoney, percentOf } from "@/lib/money";
import { count, day, duration, future } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { purposeWords, verbWords } from "@/lib/words";
import { useProof } from "../proof";
import { Deadline, MoneyLimit, PermissionLimit, WorkingLimit, workingWords } from "./blanks";
import styles from "./Limits.module.css";
import { ThisJob } from "./ThisJob";
import { Verbs } from "./Verbs";

/** Along the foot: money, time and what it may do, always in view and changed where they stand. */
export function Limits() {
  const { job, search, open } = useProof();
  const [drawer, setDrawer] = useState(false);
  const isPhone = useIsPhone();
  const error = useLimitsProblem(job.id);
  return (
    <Panel title="Limits" quietTitle open={search.panel === "limits"} onClose={() => open(undefined)} className={styles.limits}>
      <div className={styles.drawer} data-open={drawer || undefined} id="limits-drawer">
        {/* It reads every payment of the job again whenever something happens, so only while it is open. */}
        {(isPhone ? search.panel === "limits" : drawer) && <Details />}
      </div>
      <div className={styles.strip}>
        <Money />
        <Time />
        <Rules />
        <div className={styles.last}>
          <Verbs />
          <TextButton className={styles.all} aria-expanded={drawer} aria-controls="limits-drawer" onClick={() => setDrawer(!drawer)}>
            {drawer ? "Fewer details" : "All limits"}
          </TextButton>
        </div>
      </div>
      {error && <Problem error={error} />}
    </Panel>
  );
}

function Money() {
  const { spend } = useProof().job;
  const { spent_usd: spent, reserved_usd: held, limit_usd: limit } = spend;
  return (
    <div className={styles.cell}>
      {limit !== null && <Gauge used={percentOf(spent, limit)} held={percentOf(held, limit)} />}
      <p>
        <strong>{formatMoney(spent)}</strong> spent
        {Number(held) > 0 && (
          <>
            , <strong>{formatMoney(held)}</strong> held
          </>
        )}
        , of <MoneyLimit />
      </p>
    </div>
  );
}

function Time() {
  const { time, limits } = useProof().job;
  const { working_seconds: worked, working_limit_seconds: limit } = time;
  return (
    <div className={styles.cell}>
      {limit !== null && <Gauge used={percentOf(worked, limit)} />}
      <p>
        <strong>{duration(worked)}</strong> of <WorkingLimit />, {limits.deadline_at !== null && "due "}
        <Deadline />
      </p>
    </div>
  );
}

function Rules() {
  const { job } = useProof();
  const { limits } = job;
  const may = verbList("allow", limits.permissions);
  const asks = verbList("ask", limits.permissions);
  const never = verbList("deny", limits.permissions);
  return (
    <div className={`${styles.cell} ${styles.rules}`}>
      <p>
        {may && (
          <>
            <b>May</b> {may}.{" "}
          </>
        )}
        {asks && (
          <>
            <b>Asks first</b> to {asks}.{" "}
          </>
        )}
        {never && (
          <>
            <b>May not</b> {never}.
          </>
        )}
      </p>
      <p>
        <b>Uses</b> {sourceRuleWords(limits)}.{" "}
        {limits.sources.some((each) => each.field === "source_mode" && each.layer === "brief") && (
          <span className="quiet">{setBy("source_mode", job)}.</span>
        )}
        {limits.as_of && <span className="quiet">{` Nothing published after ${day(limits.as_of)}.`}</span>}
      </p>
    </div>
  );
}

/** Every limit with who set it, and where the money went. */
function Details() {
  const { job } = useProof();
  const { limits, spend, time } = job;
  const models = useModels().data;
  const now = useNow();
  return (
    <div className={styles.columns}>
      <section aria-label="Money">
        <h3>Money</h3>
        <Split />
        <p className="quiet">
          {limits.budget_usd !== null && `${setBy("budget_usd", job)}. `}
          {limits.budget_firm ? "It stops before it would go over." : "It may go over to finish a step."}
        </p>
        {spend.calls > 0 && (
          <p className="quiet">{`${count(spend.calls, "call")} to a model, with ${tokens(spend.input_tokens)} tokens read and ${tokens(spend.output_tokens)} written.`}</p>
        )}
        {spend.unknown_calls > 0 && (
          <p>{`${count(spend.unknown_calls, "call")} came back without a cost, so the real total is a little higher.`}</p>
        )}
      </section>
      <section aria-label="Time">
        <h3>Time</h3>
        <dl className={styles.split}>
          <Row term="Worked">{duration(time.working_seconds)}</Row>
          {time.waiting_seconds > 0 && <Row term="Waited for you">{duration(time.waiting_seconds)}</Row>}
          <Row term="Working time" by={setBy("working_minutes", job)}>
            {workingWords(limits.working_minutes)}
          </Row>
          {limits.deadline_at && (
            <Row term="Deadline" by={setBy("deadline_at", job)}>
              {future(limits.deadline_at, now)}
            </Row>
          )}
        </dl>
        {time.unlikely_to_fit && <p>{time.unlikely_to_fit}</p>}
      </section>
      <section aria-label="Permission">
        <h3>What it may do</h3>
        <dl className={styles.split}>
          {VERBS.map((verb) => (
            <Row key={verb} term={permissionTerm(verb)} by={permissionSetBy(verb, job) ?? undefined}>
              <PermissionLimit verb={verb} />
            </Row>
          ))}
        </dl>
        <p className="quiet">These start as your organisation and your defaults have them. You can narrow them for this job, and not widen them.</p>
      </section>
      <section aria-label="Sources and models">
        <h3>Sources and models</h3>
        <dl className={styles.split}>
          <Row term="Sources" by={setBy("source_mode", job)}>
            {sourceRuleWords(limits)}
          </Row>
          {limits.freshness_days !== null && <Row term="No older than">{count(limits.freshness_days, "day")}</Row>}
          {limits.blocked_domains.length > 0 && <Row term="Never">{limits.blocked_domains.join(", ")}</Row>}
          <Row term="Written by">{modelName(job.model, models)}</Row>
          <Row term="Judged by">{job.review_model === job.model ? "The same model" : modelName(job.review_model, models)}</Row>
        </dl>
        <p className="quiet">
          {limits.require_no_training ? "Only providers that do not train on what they are sent." : "Providers may train on what they are sent."}
        </p>
        <Wordings />
      </section>
      <ThisJob />
    </div>
  );
}

/** Which version of each prompt this job was done with, to compare it with a job done later. */
function Wordings() {
  const used = Object.entries(useProof().job.prompt_versions).toSorted(([a], [b]) => a.localeCompare(b));
  if (used.length === 0) return null;
  return (
    <details className={styles.wordings}>
      <summary>{`${count(used.length, "prompt")} used`}</summary>
      <ul>
        {used.map(([name, version]) => (
          <li key={name}>
            <Link to="/learning" search={{ part: "prompts", prompt: name }}>
              {name}
            </Link>
            {`, version ${version}`}
          </li>
        ))}
      </ul>
    </details>
  );
}

const compact = new Intl.NumberFormat("en-GB", { notation: "compact", maximumSignificantDigits: 3 });
const tokens = (amount: number) => compact.format(amount);

const permissionTerm = (verb: Verb) => verbWords[verb].replace(/^./, (first) => first.toUpperCase());

function Row({ term, by, children }: { term: string; by?: string | undefined; children: React.ReactNode }) {
  return (
    <div>
      <dt>{term}</dt>
      <dd>
        {children}
        {by && <span className={styles.by}>{by}</span>}
      </dd>
    </div>
  );
}

function Split() {
  const { job } = useProof();
  const entries = useSpend(job.id).data ?? [];
  const parts = Object.entries(job.spend.by_purpose).filter(([, amount]) => Number(amount) > 0);
  const inFlight = entries.filter((entry) => !entry.settled).length;
  return (
    <dl className={styles.split}>
      {parts.map(([purpose, amount]) => (
        <Row key={purpose} term={purposeWords[purpose as keyof typeof purposeWords]}>
          {formatMoney(amount)}
        </Row>
      ))}
      {Number(job.spend.reserved_usd) > 0 && (
        <Row term={inFlight > 0 ? `Held for ${count(inFlight, "call")} not yet answered` : "Held for calls not yet answered"}>
          {formatMoney(job.spend.reserved_usd)}
        </Row>
      )}
    </dl>
  );
}
