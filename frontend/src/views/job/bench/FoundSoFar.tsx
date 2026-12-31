import { useState } from "react";
import type { Claim, JobDetail, Strand } from "@/api/contract";
import { useStopAssistant } from "@/api/rounds";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { StandMark } from "@/components/StandMark";
import { useLive } from "@/events/live";
import { count } from "@/lib/time";
import { list, numberWord } from "@/lib/words";
import { assistantsOf, isAtWork } from "../assistants/atWork";
import { isMade, newestOf } from "../brief/standing";
import { useProof } from "../proof";
import styles from "./FoundSoFar.module.css";

/** More of them are folded. */
const HELPERS = 4;
const FINDINGS = 5;
/** Under the name of one that is still at work. */
const LATEST = 3;

/** What Dobby says it has reached, as long as nothing newer can be seen. */
export function reachedOf(job: Pick<JobDetail, "milestones" | "deliverables">): string {
  const last = job.milestones.at(-1);
  const newest = newestOf(job);
  return last && (!newest || last.at > newest.created_at) ? last.text : "";
}

interface Found {
  reached: string;
  team: readonly Strand[];
  /** What nobody of the team found, the latest first. */
  rest: readonly Claim[];
}

/** Before there is a version, everything. Afterwards only what is under way, and what no file uses. */
export function foundIn(job: JobDetail): Found {
  const isBeside = isMade(job);
  const all = assistantsOf(job);
  const team = isBeside ? all.filter(isAtWork) : [...all.filter(isAtWork), ...all.filter((each) => !isAtWork(each))];
  const theirs = new Set(team.flatMap(({ claims }) => claims));
  return { reached: reachedOf(job), team, rest: job.claims.filter(({ number, deliverable_ids: used }) => !theirs.has(number) && !(isBeside && used.length > 0)).toReversed() };
}

export const hasFound = (job: JobDetail): boolean => {
  const { reached, team, rest } = foundIn(job);
  return reached !== "" || team.length + rest.length > 0;
};

/** The thinking that somebody can correct: what is reached, who is at work on what, and what was found with where it stands. */
export function FoundSoFar() {
  const { job } = useProof();
  const { reached, team, rest } = foundIn(job);
  const isBeside = isMade(job);
  const working = team.filter(isAtWork);
  const ended = team.filter((each) => !isAtWork(each));
  const folded = ended.slice(HELPERS);
  if (!hasFound(job)) return null;
  return (
    <div className={styles.found} data-beside={isBeside || undefined}>
      {reached && (
        <section aria-label="Reached so far">
          <h3>Reached so far</h3>
          <p className="pencil" dir="auto">
            {reached}
          </p>
        </section>
      )}
      {team.length > 0 && (
        <section aria-label="Assistants">
          <h3>{working.length > 0 && job.status === "running" ? "Assistants at work" : "Assistants"}</h3>
          <ul>
            {[...working, ...ended.slice(0, HELPERS)].map((each) => (
              <One key={each.id} assistant={each} />
            ))}
          </ul>
          {folded.length > 0 && (
            <details>
              <summary>{`${numberWord(folded.length)} more ${folded.length === 1 ? "has" : "have"} ended, with ${count(folded.flatMap(({ claims }) => claims).length, "finding")}`}</summary>
              <ul>
                {folded.map((each) => (
                  <One key={each.id} assistant={each} />
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
      {rest.length > 0 && (
        <section aria-label="Found so far">
          <h3>{isBeside ? "Found, not used so far" : "Found so far"}</h3>
          <Findings claims={rest.slice(0, FINDINGS)} />
          {rest.length > FINDINGS && (
            <details>
              <summary>{`${rest.length - FINDINGS} more`}</summary>
              <Findings claims={rest.slice(FINDINGS)} />
            </details>
          )}
        </section>
      )}
    </div>
  );
}

/** Each statement as it would stand in the work, with the name of its source. Pressed, it can be corrected. */
function Findings({ claims }: { claims: readonly Claim[] }) {
  const { job, go, open } = useProof();
  return (
    <ul className={styles.findings}>
      {claims.map(({ number, text, evidence }) => {
        const source = job.sources.find(({ id }) => id === evidence[0]?.source_id);
        return (
          <li key={number}>
            <button
              type="button"
              dir="auto"
              onClick={() => {
                go({ claim: number, check: undefined });
                open("evidence");
              }}
            >
              {text}
            </button>
            {source && (
              <span className="quiet small" dir="auto">
                {source.title}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

const ends: Partial<Record<Strand["status"], string>> = { done: "It reports:", failed: "It gave up:", stopped: "It was stopped:" };

/** The name of one at work opens the two things a person can do about it. */
function One({ assistant }: { assistant: Strand }) {
  const { job, mayAct, instruct } = useProof();
  const [open, setOpen] = useState(false);
  const stop = useStopAssistant(job.id);
  const said = useLive(job.id).findLast((event) => event.kind === "activity" && event.data["strand_id"] === assistant.id)?.data["activity"];
  const { id, title, status, activity, result, lines, claims } = assistant;
  const busy = isAtWork(assistant);
  const goes = job.status === "running";
  const step = status === "waiting" ? "Waits for its turn" : (typeof said === "string" && said) || activity || "At work";
  return (
    <li className={styles.one}>
      <div>
        <h4 dir="auto">
          {busy && mayAct ? (
            <TextButton aria-expanded={open} onClick={() => setOpen(!open)}>
              {title}
            </TextButton>
          ) : (
            title
          )}
        </h4>
        <p className="quiet small">{lines.length === 0 ? "For all lines" : `For ${lines.length === 1 ? "line" : "lines"} ${list(lines.map(String))}`}</p>
      </div>
      <div>
        {busy ? (
          <>
            {goes ? (
              <p className={styles.step}>
                {status === "running" && <StandMark state="now" quiet />}
                <span dir="auto">{step}</span>
              </p>
            ) : (
              <p>Stands still with the job.</p>
            )}
            <Findings claims={job.claims.filter(({ number }) => claims.includes(number)).toReversed().slice(0, LATEST)} />
          </>
        ) : (
          <>
            <p className="quiet small">{ends[status] ?? "It ended:"}</p>
            <p className="pencil" dir="auto">
              {result || "It left no report."}
            </p>
          </>
        )}
        {open && busy && (
          <p className={styles.verbs}>
            <TextButton onClick={() => instruct({ strandId: id })}>Tell it something</TextButton>
            <TextButton disabled={stop.isPending} onClick={() => stop.mutate(id)}>
              Stop it
            </TextButton>
          </p>
        )}
        {stop.error && <Problem error={stop.error} />}
      </div>
    </li>
  );
}
