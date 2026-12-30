import { useState } from "react";
import type { TriggerInput } from "@/api/contract";
import { nextRuns, readCron } from "@/lib/cron";
import type { Rhythm } from "@/lib/schedule";
import { dayOfMonthWords, readRhythm, readTime, WEEKDAY_NAMES, writeRhythm } from "@/lib/schedule";
import { useNow } from "@/lib/useNow";
import { localZone, zones, zoneWords } from "@/lib/zones";
import { BlankChoice, BlankText } from "../Blank";
import styles from "./Plan.module.css";

type Every = Rhythm["every"] | "cron";

const EVERY: readonly { value: Every; label: string }[] = [
  { value: "hour", label: "every hour" },
  { value: "day", label: "every day" },
  { value: "weekday", label: "every weekday" },
  { value: "week", label: "every week" },
  { value: "month", label: "every month" },
  { value: "cron", label: "on a cron schedule" },
];

/** Dobby refuses to start the same work more often than this. */
const LEAST_MINUTES = 5;

/** "Run it every week on Mondays at 09:00, London time." Anything it cannot say stays a cron line. */
export function RhythmSentence({ value, onChange }: { value: TriggerInput; onChange: (trigger: TriggerInput) => void }) {
  const cron = value.cron ?? "";
  const zone = value.timezone ?? "UTC";
  const rhythm = readRhythm(cron);
  const [asCron, setAsCron] = useState(rhythm === null);
  const every: Every = asCron || !rhythm ? "cron" : rhythm.every;
  const time = rhythm && "time" in rhythm ? rhythm.time : "09:00";
  const change = (next: Rhythm) => onChange({ ...value, cron: writeRhythm(next) });

  const changeEvery = (next: Every) => {
    setAsCron(next === "cron");
    if (next === "cron") return;
    change(rhythmFor(next, time));
  };

  return (
    <>
      <BlankChoice label="How often" value={every} set options={EVERY} onChange={changeEvery} />
      {every !== "cron" && rhythm && <Details rhythm={rhythm} onChange={change} />}
      {every === "cron" && (
        <>
          {" "}
          <BlankText
            label="Cron schedule: minute, hour, day of the month, month, day of the week"
            value={cron}
            set
            placeholder="0 9 * * 1-5"
            read={readLine}
            onChange={(line) => onChange({ ...value, cron: line })}
          />
        </>
      )}
      , <ZoneBlank value={zone} onChange={(timezone) => onChange({ ...value, timezone })} /> time
    </>
  );
}

function rhythmFor(every: Rhythm["every"], time: string): Rhythm {
  switch (every) {
    case "hour":
      return { every, minute: 0 };
    case "week":
      return { every, time, days: [1] };
    case "month":
      return { every, time, day: 1 };
    default:
      return { every, time };
  }
}

function readLine(text: string): { value: string } | { problem: string } {
  const cron = readCron(text);
  if (!cron) return { problem: "Write five fields: minute, hour, day, month and weekday, such as 0 9 * * 1-5." };
  const runs = nextRuns(cron, "UTC", Date.now(), 30);
  if (runs.length === 0) return { problem: "This never comes round." };
  if (runs.some((run, index) => index > 0 && run - runs[index - 1]! < LEAST_MINUTES * 60_000)) {
    return { problem: `Leave at least ${LEAST_MINUTES} minutes between two runs.` };
  }
  return { value: text.trim().split(/\s+/).join(" ") };
}

function Details({ rhythm, onChange }: { rhythm: Rhythm; onChange: (rhythm: Rhythm) => void }) {
  if (rhythm.every === "hour") {
    const minutes = [...new Set([0, 15, 30, 45, rhythm.minute])].toSorted((a, b) => a - b);
    return (
      <>
        {" at "}
        <BlankChoice
          label="Minutes past the hour"
          value={String(rhythm.minute)}
          set
          options={minutes.map((each) => ({ value: String(each), label: each === 0 ? "the full hour" : `${each} minutes past` }))}
          onChange={(minute) => onChange({ every: "hour", minute: Number(minute) })}
        />
      </>
    );
  }
  return (
    <>
      {rhythm.every === "week" && (
        <>
          {" on "}
          <Weekdays days={rhythm.days} onChange={(days) => onChange({ ...rhythm, days })} />
        </>
      )}
      {rhythm.every === "month" && (
        <>
          {" on the "}
          <BlankChoice
            label="Day of the month"
            value={String(rhythm.day)}
            set
            options={[...Array.from({ length: 31 }, (_, index) => index + 1), "last" as const].map((each) => ({ value: String(each), label: dayOfMonthWords(each) }))}
            onChange={(day) => onChange({ ...rhythm, day: day === "last" ? "last" : Number(day) })}
          />
        </>
      )}
      {" at "}
      <BlankText
        label="Time of day"
        value={rhythm.time}
        set
        read={(text) => {
          const time = readTime(text);
          return time === null ? { problem: "Write a time, such as 09:30." } : { value: time };
        }}
        onChange={(time) => onChange({ ...rhythm, time })}
      />
    </>
  );
}

const WEEK = [1, 2, 3, 4, 5, 6, 0];

function Weekdays({ days, onChange }: { days: readonly number[]; onChange: (days: number[]) => void }) {
  return (
    <span className={styles.days} role="group" aria-label="Days of the week">
      {WEEK.map((day) => {
        const chosen = days.includes(day);
        return (
          <button
            key={day}
            type="button"
            aria-pressed={chosen}
            onClick={() => {
              const next = chosen ? days.filter((each) => each !== day) : [...days, day];
              // The last one stays: work that runs on no day would be off without saying so.
              if (next.length > 0) onChange(next.toSorted((a, b) => a - b));
            }}
          >
            {WEEKDAY_NAMES[day]?.slice(0, 3)}
            <span className="visually-hidden">{WEEKDAY_NAMES[day]?.slice(3)}</span>
          </button>
        );
      })}
    </span>
  );
}

function ZoneBlank({ value, onChange }: { value: string; onChange: (zone: string) => void }) {
  const near = [localZone(), value];
  return (
    <BlankChoice
      label="Time zone"
      value={value}
      options={zones(near).map((zone) => ({ value: zone, label: near.includes(zone) ? zoneWords(zone) : zone.replaceAll("_", " ") }))}
      onChange={onChange}
    />
  );
}

/** The next runs of a cron schedule, in the reader's own time. */
export function useNextRuns({ kind, cron, timezone }: TriggerInput, count: number): number[] {
  const now = useNow();
  const read = kind === "cron" ? readCron(cron ?? "") : null;
  return read ? nextRuns(read, timezone ?? "UTC", now, count) : [];
}
