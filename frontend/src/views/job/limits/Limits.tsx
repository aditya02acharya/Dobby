import { useState } from "react";
import type { EffectiveLimits, JobDetail, Limits as LimitFields, Verb } from "@/api/contract";
import { useChangeModel, useLimitsProblem } from "@/api/jobs";
import { useGateways, useModels, useSettings } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { ModelPicker } from "@/components/ModelPicker";
import { Panel } from "@/components/Panel";
import { Problem } from "@/components/Said";
import { modelName } from "@/lib/models";
import { isDefault, permissionSetBy, setBy, sourceRuleWords, usuallyAllowed, VERBS } from "@/lib/limits";
import { formatMoney } from "@/lib/money";
import { count, day, duration } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { list, purposeWords, verbWords } from "@/lib/words";
import { HowItWent } from "../JobHead";
import { useProof } from "../proof";
import { AllChecks } from "./AllChecks";
import { Deadline, MoneyLimit, PermissionLimit, WorkingLimit, workingWords } from "./blanks";
import styles from "./Limits.module.css";
import { ThisJob } from "./ThisJob";
import { Ended } from "./Ended";
import { Verbs } from "./Verbs";

/** Along the foot: money and time, and whatever else this job has of its own. The rest is one press away. */
export function Limits() {
  const { job, search, open, ended } = useProof();
  const [drawer, setDrawer] = useState(false);
  const isPhone = useIsPhone();
  const error = useLimitsProblem(job.id);
  return (
    <Panel title={ended ? "Details" : "Limits"} quietTitle open={search.panel === "limits"} onClose={() => open(undefined)} className={styles.limits}>
      <div className={styles.drawer} data-open={drawer || undefined} id="limits-drawer">
        {(isPhone ? search.panel === "limits" : drawer) && <Details onGo={() => setDrawer(false)} />}
      </div>
      <div className={styles.strip}>
        {!ended && (
          <>
            <p>
              <Money />
            </p>
            <p>
              <Time />
            </p>
            <Rules />
          </>
        )}
        <div className={styles.last}>
          {!ended && <HowItWent />}
          <Verbs />
          <TextButton aria-expanded={drawer} aria-controls="limits-drawer" onClick={() => setDrawer(!drawer)}>
            {drawer ? "Fewer details" : ended ? "Details" : "All limits"}
          </TextButton>
        </div>
      </div>
      {error && <Problem error={error} />}
    </Panel>
  );
}

function Money() {
  const { spend, round } = useProof().job;
  // Each round has the limits to itself.
  const inRound = round > 1;
  return (
    <>
      <strong>{formatMoney(inRound ? spend.round_usd : spend.spent_usd)}</strong> of <MoneyLimit />
      {inRound && ` in round ${round}`}
    </>
  );
}

function Time() {
  const { time, limits, round } = useProof().job;
  return (
    <>
      <strong>{duration(round > 1 ? time.round_working_seconds : time.working_seconds)}</strong> of <WorkingLimit />
      {limits.deadline_at !== null && (
        <>
          , due <Deadline />
        </>
      )}
    </>
  );
}

/** What this job may do and use, only where it differs from every other job, and who said so. */
function Rules() {
  const { job } = useProof();
  const { limits } = job;
  const own = useOwnVerbs();
  const asks = own.filter((verb) => limits.permissions[verb] === "ask");
  const never = own.filter((verb) => limits.permissions[verb] === "deny");
  const said = [
    asks.length > 0 && `Asks first to ${list(asks.map((verb) => verbWords[verb]), "or")}. ${settersOf(asks, job)}.`,
    never.length > 0 && `May not ${list(never.map((verb) => verbWords[verb]), "or")}. ${settersOf(never, job)}.`,
    isOwn("source_mode", limits) && `Uses ${sourceRuleWords(limits)}. ${setBy("source_mode", job)}.`,
    limits.as_of && isOwn("as_of", limits) && `Nothing published after ${day(limits.as_of)}. ${setBy("as_of", job)}.`,
  ].filter(Boolean);
  if (said.length === 0) return null;
  return <p className={styles.rules}>{said.join(" ")}</p>;
}

/** Whether somebody set it for this job, here or in the brief. */
const isOwn = (field: keyof LimitFields, limits: EffectiveLimits): boolean =>
  limits.sources.some((each) => each.field === field && (each.layer === "job" || each.layer === "brief"));

/** "Set by line 2 and set for this job" */
const settersOf = (verbs: readonly Verb[], job: JobDetail): string =>
  list([...new Set(verbs.flatMap((verb) => permissionSetBy(verb, job) ?? []))]).replace(/(?<=, | and )Set/g, "set");

/** The effects that this job is held to more narrowly than others. */
function useOwnVerbs(): Verb[] {
  const { job } = useProof();
  const settings = useSettings().data;
  if (!settings) return [];
  const usual = usuallyAllowed(settings.organisation, settings.defaults);
  return VERBS.filter((verb) => permissionSetBy(verb, job) !== null && (job.limits.permissions[verb] ?? "ask") !== usual[verb]);
}

/** Where the money went, every limit that can be changed, and who set those that are not as usual. */
function Details({ onGo }: { onGo: () => void }) {
  const { job, ended } = useProof();
  const { limits, spend, time } = job;
  const own = useOwnVerbs();
  const verbs = ended ? own : VERBS;
  const setter = (field: keyof LimitFields) => (isDefault(field, limits) ? undefined : setBy(field, job));
  const parts = Object.entries(spend.by_purpose).filter(([, amount]) => Number(amount) > 0);
  return (
    <>
      {ended ? (
        <Ended />
      ) : (
        <p className="phone-only">
          <HowItWent />
        </p>
      )}
      <div className={styles.columns}>
        <section aria-label="Money">
          <h3>Money</h3>
          <dl className={styles.split}>
            {parts.map(([purpose, amount]) => (
              <Row key={purpose} term={purposeWords[purpose as keyof typeof purposeWords]}>
                {formatMoney(amount)}
              </Row>
            ))}
            {(ended || setter("budget_usd")) && (
              <Row term="Limit" by={setter("budget_usd")}>
                {limits.budget_usd === null ? "None" : formatMoney(limits.budget_usd)}
              </Row>
            )}
          </dl>
          {spend.unknown_calls > 0 && (
            <p>{`${count(spend.unknown_calls, "call")} came back without a cost, so the real total is a little higher.`}</p>
          )}
        </section>
        <section aria-label="Time">
          <h3>Time</h3>
          <dl className={styles.split}>
            {ended && <Row term="Worked">{duration(time.working_seconds)}</Row>}
            {time.waiting_seconds > 0 && <Row term="Waited for you">{duration(time.waiting_seconds)}</Row>}
            {(ended || setter("working_minutes")) && (
              <Row term="Limit" by={setter("working_minutes")}>
                {workingWords(limits.working_minutes)}
              </Row>
            )}
            {(!ended || limits.deadline_at) && (
              <Row term="Deadline" by={setter("deadline_at")}>
                <Deadline />
              </Row>
            )}
          </dl>
        </section>
        {verbs.length > 0 && (
          <section aria-label="Permission">
            <h3>What it may do</h3>
            <dl className={styles.split}>
              {verbs.map((verb) => (
                <Row key={verb} term={permissionTerm(verb)} by={permissionSetBy(verb, job) ?? undefined}>
                  <PermissionLimit verb={verb} />
                </Row>
              ))}
            </dl>
          </section>
        )}
        <section aria-label="Sources and models">
          <h3>Sources and models</h3>
          <dl className={styles.split}>
            <Row term="Sources" by={setter("source_mode")}>
              {sourceRuleWords(limits)}
            </Row>
            {limits.freshness_days !== null && <Row term="No older than">{count(limits.freshness_days, "day")}</Row>}
            {limits.blocked_domains.length > 0 && <Row term="Never">{limits.blocked_domains.join(", ")}</Row>}
            <Models />
          </dl>
          {limits.require_no_training && <p className="quiet">Only providers that do not train on what they are sent.</p>}
        </section>
        <ThisJob />
      </div>
      <AllChecks onGo={onGo} />
    </>
  );
}

/** Which models work here. While the job works, another can take over from the next step. */
function Models() {
  const { job, ended, mayAct } = useProof();
  const models = useModels().data;
  const gateways = useGateways().data;
  const settings = useSettings().data;
  const change = useChangeModel(job.id);
  if (ended || !mayAct || !models || !gateways || !settings) {
    return (
      <>
        <Row term="Written by">{modelName(job.model, models)}</Row>
        <Row term="Judged by">{job.review_model === job.model ? "The same model" : modelName(job.review_model, models)}</Row>
      </>
    );
  }
  const offered = { models, gateways, organisation: settings.organisation, limits: job.limits };
  return (
    <>
      <Row term="Written by">
        <ModelPicker {...offered} label="Model that does the work" value={job.model} usual={null} onChange={(model) => model && change.mutate({ model })} />
      </Row>
      <Row term="Judged by">
        <ModelPicker {...offered} label="Model that checks it" value={job.review_model || job.model} usual={null} onChange={(model) => model && change.mutate({ review_model: model })} />
      </Row>
      {change.error && <Problem error={change.error} />}
    </>
  );
}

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
