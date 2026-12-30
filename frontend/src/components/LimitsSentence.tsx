import { useState } from "react";
import type { Limits, LimitsInput, OrganisationPolicy, Permission, SourceMode } from "@/api/contract";
import { formatMoney, readMoney } from "@/lib/money";
import { duration, future } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { BlankChoice, BlankText } from "./Blank";
import styles from "./LimitsSentence.module.css";

export interface LimitsSentenceProps {
  /** Only the limits set for this job. Whatever is missing follows `defaults`. */
  value: LimitsInput;
  onChange: (limits: LimitsInput) => void;
  defaults: Limits;
  /** The organisation's outer bound, stated under the sentence. */
  organisation?: Pick<OrganisationPolicy, "max_job_usd"> | undefined;
  /** Work that repeats has no deadline: a fixed one would only suit the first run. */
  repeats?: boolean;
}

/**
 * A job's limits as a sentence with blanks. A dashed underline is a default, ink is a limit
 * changed for this job. Choosing the default again removes the limit from `value`.
 */
export function LimitsSentence({ value, onChange, defaults, organisation, repeats = false }: LimitsSentenceProps) {
  const change = <K extends keyof Limits>(field: K, next: LimitsInput[K]) => {
    const { [field]: _, ...rest } = value;
    const isDefault = JSON.stringify(next) === JSON.stringify(defaults[field]);
    onChange(isDefault ? rest : { ...rest, [field]: next });
  };
  const isSet = (field: keyof Limits) => value[field] !== undefined;
  const ceiling = organisation?.max_job_usd ?? null;
  const changed = Object.keys(value).length > 0;

  return (
    <div className={styles.limits}>
      <p className={styles.sentence}>
        Spend up to{" "}
        <MoneyBlank
          value={value.budget_usd === undefined ? defaults.budget_usd : value.budget_usd}
          set={isSet("budget_usd")}
          ceiling={ceiling}
          onChange={(amount) => change("budget_usd", amount)}
        />{" "}
        and work for up to{" "}
        <WorkingTimeBlank
          value={value.working_minutes === undefined ? defaults.working_minutes : value.working_minutes}
          fallback={defaults.working_minutes}
          set={isSet("working_minutes")}
          onChange={(minutes) => change("working_minutes", minutes)}
        />
        {!repeats && (
          <>
            , finishing{" "}
            <DeadlineBlank
              value={value.deadline_at ?? null}
              set={isSet("deadline_at")}
              onChange={(moment) => change("deadline_at", moment)}
            />
          </>
        )}
        {repeats && " each time"}. Use{" "}
        <SourcesBlank value={value} defaults={defaults} onChange={onChange} />. Before it shares, publishes or spends,
        Dobby must{" "}
        <OutsideBlank value={value} defaults={defaults} onChange={(permissions) => change("permissions", permissions)} />.
      </p>
      <p className="quiet small">
        {changed ? `What is in ink is for this ${repeats ? "work" : "job"} only. The rest are your defaults.` : "These are your defaults."}
        {ceiling !== null && ` Your organisation allows up to ${formatMoney(ceiling)} a job.`}
      </p>
    </div>
  );
}

// --- The blanks --------------------------------------------------------------------------------

function MoneyBlank(props: {
  value: string | number | null;
  set: boolean;
  ceiling: string | null;
  onChange: (amount: string) => void;
}) {
  return (
    <BlankText
      label="Spending limit in dollars"
      value={props.value === null ? "" : formatMoney(props.value)}
      placeholder="no set amount"
      set={props.set}
      inputMode="decimal"
      read={(text) => {
        const amount = readMoney(text);
        if (amount === null) return { problem: "Write an amount, such as 12.00." };
        if (props.ceiling !== null && Number(amount) > Number(props.ceiling)) {
          return { problem: `Your organisation allows at most ${formatMoney(props.ceiling)}.` };
        }
        return { value: amount };
      }}
      onChange={props.onChange}
    />
  );
}

const WORKING_TIMES = [30, 60, 180, 480];

function WorkingTimeBlank(props: {
  value: number | null;
  fallback: number | null;
  set: boolean;
  onChange: (minutes: number | null) => void;
}) {
  const offered = [...WORKING_TIMES, ...[props.fallback, props.value].filter((each) => each !== null)];
  const minutes = [...new Set(offered)].toSorted((a, b) => a - b);
  return (
    <BlankChoice
      label="Working time"
      value={String(props.value)}
      set={props.set}
      options={[
        ...minutes.map((each) => ({ value: String(each), label: inFull(each) })),
        { value: "null", label: "as long as it takes" },
      ]}
      onChange={(choice) => props.onChange(choice === "null" ? null : Number(choice))}
    />
  );
}

function inFull(minutes: number): string {
  if (minutes < 60) return `${minutes} minutes`;
  if (minutes % 60 === 0) return minutes === 60 ? "1 hour" : `${minutes / 60} hours`;
  return duration(minutes * 60);
}

function atHour(now: number, days: number, hour: number): Date {
  const date = new Date(now);
  date.setDate(date.getDate() + days);
  date.setHours(hour, 0, 0, 0);
  return date;
}

function DeadlineBlank(props: { value: string | null; set: boolean; onChange: (moment: string | null) => void }) {
  const now = useNow();
  const [choosing, setChoosing] = useState(false);
  const offered = [atHour(now, 0, 17), atHour(now, 1, 9), atHour(now, 7, 12)]
    .filter((date) => date.getTime() > now)
    .map((date) => date.toISOString());
  const options = [...new Set([...offered, ...(props.value ? [props.value] : [])])];
  return (
    <>
      <BlankChoice
        label="Deadline"
        value={choosing ? "choose" : (props.value ?? "ready")}
        set={props.set}
        options={[
          { value: "ready", label: "when it is ready" },
          ...options.map((moment) => ({ value: moment, label: future(moment, now).replace(" at ", " by ") })),
          { value: "choose", label: "by a time I choose" },
        ]}
        onChange={(choice) => {
          setChoosing(choice === "choose");
          if (choice !== "choose") props.onChange(choice === "ready" ? null : choice);
        }}
      />
      {choosing && (
        <>
          {" "}
          <input
            type="datetime-local"
            className={styles.moment}
            aria-label="Date and time of the deadline"
            onChange={(event) => {
              const moment = new Date(event.target.value);
              if (!Number.isNaN(moment.getTime())) props.onChange(moment.toISOString());
            }}
          />
        </>
      )}
    </>
  );
}

type SourceRule = "open" | "listed" | "supplied_only";

function ruleOf(mode: SourceMode, domains: readonly string[]): SourceRule {
  if (mode === "supplied_only") return "supplied_only";
  return domains.length > 0 ? "listed" : "open";
}

function SourcesBlank({ value, defaults, onChange }: Pick<LimitsSentenceProps, "value" | "defaults" | "onChange">) {
  const mode = value.source_mode ?? defaults.source_mode;
  const domains = value.allowed_domains ?? defaults.allowed_domains;
  const [listing, setListing] = useState(false);
  const usual = ruleOf(defaults.source_mode, defaults.allowed_domains);
  const rule = listing ? "listed" : ruleOf(mode, domains);

  const change = (next: SourceRule) => {
    setListing(next === "listed");
    const { source_mode: _mode, allowed_domains: _domains, ...rest } = value;
    if (next === usual) return onChange(rest);
    if (next === "listed") return onChange({ ...rest, source_mode: "open", allowed_domains: [...domains] });
    return onChange({ ...rest, source_mode: next, ...(defaults.allowed_domains.length > 0 && { allowed_domains: [] }) });
  };

  return (
    <>
      <BlankChoice
        label="Sources"
        value={rule}
        set={rule !== usual}
        options={[
          { value: "open", label: "my files and the web" },
          { value: "supplied_only", label: "only the files I supply" },
          { value: "listed", label: "only sites I list" },
        ]}
        onChange={change}
      />
      {rule === "listed" && (
        <>
          :{" "}
          <BlankText
            label="Sites Dobby may use"
            value={domains.join(", ")}
            placeholder="gov.uk, example.org"
            set={value.allowed_domains !== undefined}
            read={(text) => {
              const sites = text.split(/[\s,]+/).filter(Boolean);
              return sites.every((site) => /^[\w-]+(\.[\w-]+)+$/.test(site))
                ? { value: sites.join(",") }
                : { problem: "Write site names with commas between them, such as gov.uk." };
            }}
            onChange={(sites) => onChange({ ...value, source_mode: "open", allowed_domains: sites.split(",") })}
          />
        </>
      )}
    </>
  );
}

const OUTSIDE = ["share", "publish", "spend"] as const;
type OutsideRule = "ask" | "deny" | "mixed";

function outsideRule(permissions: Record<string, Permission>): OutsideRule {
  const rules = new Set(OUTSIDE.map((verb) => permissions[verb] ?? "ask"));
  if (rules.size > 1 || rules.has("allow")) return "mixed";
  return rules.has("deny") ? "deny" : "ask";
}

/** Narrowing only: a job can ask more often than the defaults do, or do less, but never more. */
function OutsideBlank(props: {
  value: LimitsInput;
  defaults: Limits;
  onChange: (permissions: Record<string, Permission>) => void;
}) {
  const { value, defaults, onChange } = props;
  const usual = outsideRule(defaults.permissions);
  const words: Record<OutsideRule, string> = {
    mixed: "follow my usual rules",
    ask: "ask me",
    deny: "stop: none of these are allowed",
  };
  const offered: OutsideRule[] = { mixed: ["mixed", "ask", "deny"], ask: ["ask", "deny"], deny: ["deny"] }[
    usual
  ] as OutsideRule[];
  return (
    <BlankChoice
      label="Outside actions"
      value={value.permissions ? outsideRule(value.permissions) : usual}
      set={value.permissions !== undefined}
      options={offered.map((rule) => ({ value: rule, label: words[rule] }))}
      onChange={(rule) =>
        onChange(
          rule === usual
            ? defaults.permissions
            : { ...defaults.permissions, ...Object.fromEntries(OUTSIDE.map((verb) => [verb, rule as Permission])) },
        )
      }
    />
  );
}
