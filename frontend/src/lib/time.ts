// Times are shown on a 24-hour clock in the reader's own time zone, with the day only when it is
// not today.

type Moment = string | number | Date;

const LOCALE = "en-GB";
const clockFormat = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit", hour12: false });
const dayFormat = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long" });
const dayYearFormat = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "long", year: "numeric" });
const weekdayFormat = new Intl.DateTimeFormat(LOCALE, { weekday: "short", day: "numeric", month: "long" });
const longDayFormat = new Intl.DateTimeFormat(LOCALE, { weekday: "long", day: "numeric", month: "long" });

const calendarDay = (date: Date) => Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());

/** Whole calendar days from `now` to `at`: 0 is today, -1 is yesterday. */
function daysAway(at: Date, now: Date): number {
  return Math.round((calendarDay(at) - calendarDay(now)) / 86_400_000);
}

export const isToday = (at: Moment, now: Moment = Date.now()): boolean => daysAway(new Date(at), new Date(now)) === 0;

/** "10:21" */
export function clock(at: Moment): string {
  return clockFormat.format(new Date(at));
}

/** "30 December", with the year when it is not this one. */
export function day(at: Moment, now: Moment = Date.now()): string {
  const date = new Date(at);
  const sameYear = date.getFullYear() === new Date(now).getFullYear();
  return (sameYear ? dayFormat : dayYearFormat).format(date);
}

/** "Wednesday 30 December, 10:40" */
export function fullMoment(at: Moment): string {
  return `${longDayFormat.format(new Date(at)).replace(",", "")}, ${clock(at)}`;
}

/** Something that happened: "10:21", "yesterday at 17:52" or "28 December, 06:30". */
export function past(at: Moment, now: Moment = Date.now()): string {
  const away = daysAway(new Date(at), new Date(now));
  if (away === 0) return clock(at);
  if (away === -1) return `yesterday at ${clock(at)}`;
  return `${day(at, now)}, ${clock(at)}`;
}

/** For a list read by the day: "10:21" today, then "yesterday" and "28 December". */
export function pastDay(at: Moment, now: Moment = Date.now()): string {
  const away = daysAway(new Date(at), new Date(now));
  if (away === 0) return clock(at);
  return away === -1 ? "yesterday" : day(at, now);
}

/** As `past`, after a verb: "sent at 10:21", "yesterday at 17:52", "on 28 December, 06:30". */
export function pastAfterVerb(at: Moment, now: Moment = Date.now()): string {
  const words = past(at, now);
  return { "0": `at ${words}`, "-1": words }[String(daysAway(new Date(at), new Date(now)))] ?? `on ${words}`;
}

/** Something to come: "today at 17:00", "tomorrow at 09:00" or "Thu 7 January, 12:00". */
export function future(at: Moment, now: Moment = Date.now()): string {
  const date = new Date(at);
  const away = daysAway(date, new Date(now));
  if (away === 0) return `today at ${clock(at)}`;
  if (away === 1) return `tomorrow at ${clock(at)}`;
  if (away > 1 && away < 300) return `${weekdayFormat.format(date).replace(",", "")}, ${clock(at)}`;
  return `${day(at, now)}, ${clock(at)}`;
}

/** "just now", "6 minutes ago", "3 hours ago" or "4 days ago". */
export function ago(at: Moment, now: Moment = Date.now()): string {
  const minutes = Math.floor((new Date(now).getTime() - new Date(at).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${count(minutes, "minute")} ago`;
  if (minutes < 24 * 60) return `${count(Math.floor(minutes / 60), "hour")} ago`;
  return `${count(Math.floor(minutes / 1440), "day")} ago`;
}

/** "26 min", "3 h", "1 h 48 min" or, from two days on, "6 days 5 h". */
export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 1) return seconds > 0 ? "under a minute" : "0 min";
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours >= 48) return `${Math.floor(hours / 24)} days${hours % 24 === 0 ? "" : ` ${hours % 24} h`}`;
  if (hours === 0) return `${rest} min`;
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`;
}

/** For a choice of how long something may take: "30 minutes", "2 hours" or "1 h 45 min". */
export function durationInFull(minutes: number): string {
  if (minutes < 60) return count(minutes, "minute");
  return minutes % 60 === 0 ? count(minutes / 60, "hour") : duration(minutes * 60);
}

/** "1 gap", "2 gaps". Pass `plural` when adding an s is wrong. */
export function count(n: number, one: string, plural = `${one}s`): string {
  return `${n} ${n === 1 ? one : plural}`;
}
