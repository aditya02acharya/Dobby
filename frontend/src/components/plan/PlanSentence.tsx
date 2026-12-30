import type { ReactNode } from "react";
import type { NotifyWhen, Person, TriggerInput, TriggerKind } from "@/api/contract";
import { everyWords } from "@/lib/schedule";
import type { Plan } from "@/lib/standing";
import { future } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { notifyWords } from "@/lib/words";
import { localZone, zoneWords } from "@/lib/zones";
import { BlankChoice, BlankText } from "../Blank";
import { PeopleBlank } from "../PeopleBlank";
import styles from "./Plan.module.css";
import { RhythmSentence, useNextRuns } from "./RhythmSentence";

export interface PlanSentenceProps {
  value: Omit<Plan, "title">;
  onChange: (change: Partial<Plan>) => void;
  people: readonly Person[];
  me: Person | null;
  /** The address another program calls, once there is one. */
  hook?: ReactNode;
}

const KINDS: readonly { value: TriggerKind; label: string }[] = [
  { value: "cron", label: "on a schedule" },
  { value: "once", label: "once, later" },
  { value: "page_change", label: "when a page changes" },
  { value: "webhook", label: "when another program calls" },
];

/** When work runs by itself, who hears of it and when it ends, as sentences with blanks. */
export function PlanSentence({ value, onChange, people, me, hook }: PlanSentenceProps) {
  const { trigger } = value;
  const changeTrigger = (next: Partial<TriggerInput>) => onChange({ trigger: { ...trigger, ...next } });
  const atTimes = trigger.kind === "cron" || trigger.kind === "once";
  return (
    <div className={styles.plan}>
      <p className={styles.sentence}>
        Run it <BlankChoice label="What starts it" value={trigger.kind} set options={KINDS} onChange={(kind) => onChange({ trigger: triggerFor(kind, trigger) })} />
        {trigger.kind === "cron" && (
          <>
            {": "}
            <RhythmSentence value={trigger} onChange={changeTrigger} />
          </>
        )}
        {trigger.kind === "once" && (
          <>
            {", "}
            <Moment label="Date and time to start" value={trigger.at ?? null} onChange={(at) => changeTrigger({ at })} />
          </>
        )}
        {trigger.kind === "page_change" && (
          <>
            , looking <EveryBlank minutes={trigger.every_minutes ?? 60} onChange={(every_minutes) => changeTrigger({ every_minutes })} />
          </>
        )}
        .
      </p>
      {trigger.kind === "page_change" && (
        <input
          type="url"
          className={styles.address}
          data-set={trigger.url || undefined}
          aria-label="Address of the page to watch"
          placeholder="https://example.org/notices"
          value={trigger.url ?? ""}
          onChange={(event) => changeTrigger({ url: event.target.value.trim() })}
        />
      )}
      {trigger.kind === "webhook" && (hook ?? <p className="quiet small">You get an address to call once this is saved. What the program sends goes with the job.</p>)}
      {trigger.kind === "cron" && <NextRuns trigger={trigger} />}
      <p className={styles.sentence}>
        Tell{" "}
        {people.length > 1 ? (
          <PeopleBlank label="Who hears of it?" people={people} me={me} value={value.recipients} nobody="me" onChange={(recipients) => onChange({ recipients })} />
        ) : (
          "me"
        )}{" "}
        <BlankChoice
          label="When to tell"
          value={value.notify}
          options={(Object.keys(notifyWords) as NotifyWhen[]).map((when) => ({ value: when, label: notifyWords[when] }))}
          onChange={(notify) => onChange({ notify })}
        />
        .
        {trigger.kind !== "once" && (
          <>
            {" "}
            It ends <EndBlanks value={value} onChange={onChange} />.
          </>
        )}
        {atTimes && (
          <>
            {" "}
            If Dobby is off at that time,{" "}
            <BlankChoice
              label="A run that was missed"
              value={value.run_if_missed ? "run" : "skip"}
              options={[
                { value: "run", label: "run it as soon as it is back" },
                { value: "skip", label: "leave that run out" },
              ]}
              onChange={(choice) => onChange({ run_if_missed: choice === "run" })}
            />
            .
          </>
        )}
      </p>
    </div>
  );
}

function triggerFor(kind: TriggerKind, now: TriggerInput): TriggerInput {
  const timezone = now.timezone ?? localZone();
  if (kind === "cron") return { kind, timezone, cron: now.cron || "0 9 * * 1-5" };
  if (kind === "page_change") return { kind, timezone, url: now.url ?? "", every_minutes: now.every_minutes ?? 60 };
  return { kind, timezone, ...(kind === "once" && { at: now.at ?? null }) };
}

/** What still has to be filled in before a plan can be saved, or null. */
export function planProblem({ trigger }: Pick<Plan, "trigger">, now: number): string | null {
  if (trigger.kind === "once") {
    if (!trigger.at) return "Choose a date and time to start.";
    if (new Date(trigger.at).getTime() <= now) return "Choose a time that is still to come.";
  }
  if (trigger.kind === "page_change" && !/^https?:\/\/\S+\.\S+/.test(trigger.url ?? "")) return "Write the address of the page to watch, beginning with https://.";
  return null;
}

// --- The blanks --------------------------------------------------------------------------------

function EveryBlank({ minutes, onChange }: { minutes: number; onChange: (minutes: number) => void }) {
  const offered = [...new Set([15, 60, 180, 360, 1440, minutes])].toSorted((a, b) => a - b);
  return (
    <BlankChoice
      label="How often to look"
      value={String(minutes)}
      set
      options={offered.map((each) => ({ value: String(each), label: everyWords(each) }))}
      onChange={(choice) => onChange(Number(choice))}
    />
  );
}

/** What a `datetime-local` or `date` field shows for a moment: its wall clock here. */
function fieldValue(moment: string | null, length: 10 | 16): string {
  if (!moment) return "";
  const date = new Date(moment);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, length);
}

function Moment({ label, value, onChange }: { label: string; value: string | null; onChange: (moment: string | null) => void }) {
  return (
    <input
      type="datetime-local"
      className={styles.moment}
      data-set={value ? true : undefined}
      aria-label={label}
      value={fieldValue(value, 16)}
      onChange={(event) => {
        const moment = new Date(event.target.value);
        onChange(Number.isNaN(moment.getTime()) ? null : moment.toISOString());
      }}
    />
  );
}

type End = "never" | "runs" | "date" | "both";

function EndBlanks({ value, onChange }: Pick<PlanSentenceProps, "value" | "onChange">) {
  const now = useNow();
  const { ends_at: endsAt, max_runs: maxRuns } = value;
  const end: End = endsAt ? (maxRuns === null ? "date" : "both") : maxRuns === null ? "never" : "runs";
  const nextMonth = () => new Date(now + 30 * 86_400_000).toISOString();
  return (
    <>
      <BlankChoice
        label="When it ends"
        value={end}
        set={end !== "never"}
        options={[
          { value: "never", label: "when I stop it" },
          { value: "runs", label: "after some runs" },
          { value: "date", label: "on a date" },
          { value: "both", label: "on a date or after some runs" },
        ]}
        onChange={(next) =>
          onChange({
            ends_at: next === "date" || next === "both" ? (endsAt ?? nextMonth()) : null,
            max_runs: next === "runs" || next === "both" ? (maxRuns ?? 10) : null,
          })
        }
      />
      {endsAt && (
        <>
          :{" "}
          <input
            type="date"
            className={styles.moment}
            data-set
            aria-label="Last day"
            value={fieldValue(endsAt, 10)}
            onChange={(event) => {
              // To the end of that day, so that a run on it still happens
              const last = new Date(`${event.target.value}T23:59:00`);
              if (!Number.isNaN(last.getTime())) onChange({ ends_at: last.toISOString() });
            }}
          />
        </>
      )}
      {maxRuns !== null && (
        <>
          {endsAt ? " or after " : ": "}
          <BlankText
            label="Most runs"
            value={String(maxRuns)}
            set
            inputMode="numeric"
            read={(text) => (/^[1-9]\d{0,5}$/.test(text.trim()) ? { value: text.trim() } : { problem: "Write a whole number, such as 10." })}
            onChange={(text) => onChange({ max_runs: Number(text) })}
          />
          {maxRuns === 1 ? " run" : " runs"}
        </>
      )}
    </>
  );
}

// --- What it comes to --------------------------------------------------------------------------

const SHOWN = 4;

function NextRuns({ trigger }: { trigger: TriggerInput }) {
  const now = useNow();
  const runs = useNextRuns(trigger, SHOWN);
  if (runs.length === 0) return null;
  const elsewhere = trigger.timezone !== undefined && trigger.timezone !== localZone();
  return (
    <div>
      <p className="quiet small">{elsewhere ? `The next runs, in your time (${zoneWords(localZone())})` : "The next runs"}</p>
      <ol className={styles.runs}>
        {runs.map((run) => {
          const [date = "", time = ""] = future(run, now).split(/ at |, /);
          return (
            <li key={run}>
              <strong>{time}</strong>
              {date.charAt(0).toUpperCase() + date.slice(1)}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

