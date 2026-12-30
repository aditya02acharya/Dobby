import { afterGap, momentsOf, wallAt, wallNumber } from "./zones";

// Works out the next runs of a schedule, to show them before it is saved. The server decides when
// it really runs. Both follow Debian's cron, also around the days on which clocks change.

export interface Cron {
  minutes: readonly number[];
  hours: readonly number[];
  days: ReadonlySet<number>;
  lastDay: boolean;
  months: ReadonlySet<number>;
  weekdays: ReadonlySet<number>;
  /** Both the day of the month and the weekday have to match. Otherwise either will do. */
  bothDays: boolean;
  /** Runs at set times, so a run that a clock change skips is made up for, and none happens twice. */
  atSetTimes: boolean;
}

const MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const WEEKDAYS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
/** 29 February can be eight years away. */
const FARTHEST_DAYS = 366 * 8;

function numbers(field: string, low: number, high: number, names: readonly string[] = []): number[] | null {
  const read = (text: string): number | null => {
    const named = names.indexOf(text);
    const value = named >= 0 ? named + low : /^\d+$/.test(text) ? Number(text) : Number.NaN;
    return value >= low && value <= high ? value : null;
  };
  const found = new Set<number>();
  for (const term of field.split(",")) {
    const [range = "", step = "1", ...rest] = term.split("/");
    if (rest.length > 0 || !/^[1-9]\d*$/.test(step)) return null;
    const [from, to = from, ...more] = range === "*" ? [String(low), String(high)] : range.split("-");
    if (more.length > 0) return null;
    const start = read(from ?? "");
    // "5/10" goes on from 5 to the end
    const end = to === from && term.includes("/") && !range.includes("-") ? high : read(to ?? "");
    if (start === null || end === null || end < start) return null;
    for (let value = start; value <= end; value += Number(step)) found.add(value);
  }
  return [...found].toSorted((a, b) => a - b);
}

/** Null when it is not five fields that this page understands. */
export function readCron(line: string): Cron | null {
  const fields = line.trim().toUpperCase().split(/\s+/);
  if (fields.length !== 5) return null;
  const [minute, hour, day, month, weekday] = fields as [string, string, string, string, string];
  const minutes = numbers(minute, 0, 59);
  const hours = numbers(hour, 0, 23);
  const lastDay = day === "L";
  const days = lastDay ? [] : numbers(day, 1, 31);
  const months = numbers(month, 1, 12, MONTHS);
  const weekdays = numbers(weekday, 0, 7, WEEKDAYS);
  if (!minutes || !hours || !days || !months || !weekdays) return null;
  return {
    minutes,
    hours,
    days: new Set(days),
    lastDay,
    months: new Set(months),
    weekdays: new Set(weekdays.map((each) => each % 7)),
    bothDays: day.startsWith("*") || weekday.startsWith("*"),
    atSetTimes: !minute.startsWith("*") && !hour.startsWith("*"),
  };
}

function comesOn(cron: Cron, date: Date): boolean {
  if (!cron.months.has(date.getUTCMonth() + 1)) return false;
  const last = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate();
  const byDay = cron.days.has(date.getUTCDate()) || (cron.lastDay && date.getUTCDate() === last);
  const byWeekday = cron.weekdays.has(date.getUTCDay());
  return cron.bothDays ? byDay && byWeekday : byDay || byWeekday;
}

/** The next `count` runs after `after`, as moments. Fewer when it hardly ever comes round. */
export function nextRuns(cron: Cron, zone: string, after: number, count: number): number[] {
  const found: number[] = [];
  const today = wallAt(after, zone);
  const start = wallNumber({ ...today, hour: 0, minute: 0 });
  for (let away = 0; away < FARTHEST_DAYS && found.length < count; away += 1) {
    const date = new Date(start + away * 86_400_000);
    if (!comesOn(cron, date)) continue;
    const runs = cron.hours.flatMap((hour) => cron.minutes.flatMap((minute) => momentsFor(cron, zone, date, hour, minute)));
    for (const moment of [...new Set(runs)].toSorted((a, b) => a - b)) {
      if (moment > after && found.length < count) found.push(moment);
    }
  }
  return found;
}

function momentsFor(cron: Cron, zone: string, date: Date, hour: number, minute: number): number[] {
  const wall = { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate(), hour, minute };
  const moments = momentsOf(wall, zone);
  if (!cron.atSetTimes) return moments;
  return moments.length > 0 ? moments.slice(0, 1) : [afterGap(wall, zone)];
}
