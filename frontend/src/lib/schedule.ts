import type { Trigger } from "@/api/contract";
import { future } from "./time";
import { list } from "./words";
import { localZone, zoneWords } from "./zones";

// Schedules as people say them, and as the cron lines that the server keeps.

export const WEEKDAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"] as const;

/** A schedule that can be said in words. Anything else stays a cron line. */
export type Rhythm =
  | { every: "hour"; minute: number }
  | { every: "day" | "weekday"; time: string }
  | { every: "week"; time: string; days: readonly number[] }
  /** `day` is 1 to 31, or "last". */
  | { every: "month"; time: string; day: number | "last" };

const two = (value: string | number) => String(value).padStart(2, "0");

export function readRhythm(cron: string): Rhythm | null {
  const [minute = "", hour = "", day = "", month = "", weekday = "", ...rest] = cron.trim().split(/\s+/);
  if (rest.length > 0 || month !== "*" || !/^\d{1,2}$/.test(minute)) return null;
  if (hour === "*") return day === "*" && weekday === "*" ? { every: "hour", minute: Number(minute) } : null;
  if (!/^\d{1,2}$/.test(hour)) return null;
  const time = `${two(hour)}:${two(minute)}`;
  if (weekday === "*") {
    if (day === "*") return { every: "day", time };
    if (day === "L") return { every: "month", time, day: "last" };
    return /^\d{1,2}$/.test(day) ? { every: "month", time, day: Number(day) } : null;
  }
  if (day !== "*") return null;
  if (weekday === "1-5") return { every: "weekday", time };
  const days = weekday.split(",");
  if (!days.every((each) => /^[0-7]$/.test(each))) return null;
  return { every: "week", time, days: [...new Set(days.map((each) => Number(each) % 7))].toSorted((a, b) => a - b) };
}

export function writeRhythm(rhythm: Rhythm): string {
  if (rhythm.every === "hour") return `${rhythm.minute} * * * *`;
  const [hour = "9", minute = "0"] = rhythm.time.split(":");
  const at = `${Number(minute)} ${Number(hour)}`;
  switch (rhythm.every) {
    case "day":
      return `${at} * * *`;
    case "weekday":
      return `${at} * * 1-5`;
    case "week":
      return `${at} * * ${rhythm.days.join(",")}`;
    case "month":
      return `${at} ${rhythm.day === "last" ? "L" : rhythm.day} * *`;
  }
}

/** Reads "9", "9:30", "0930" or "9.30 pm" as a time on a 24-hour clock, or null when it is none. */
export function readTime(text: string): string | null {
  const [, hours, minutes = "0", half] = /^(\d{1,2})(?:[:.h ]?(\d{2}))?\s*(am|pm)?$/i.exec(text.trim()) ?? [];
  if (hours === undefined) return null;
  let hour = Number(hours);
  if (half) {
    if (hour < 1 || hour > 12) return null;
    hour = (hour % 12) + (half.toLowerCase() === "pm" ? 12 : 0);
  }
  return hour < 24 && Number(minutes) < 60 ? `${two(hour)}:${two(minutes)}` : null;
}

/** Weeks start on Monday when read aloud: "Mondays and Thursdays". */
export function weekdayWords(days: readonly number[]): string {
  const inOrder = days.toSorted((a, b) => ((a + 6) % 7) - ((b + 6) % 7));
  return list(inOrder.map((each) => `${WEEKDAY_NAMES[each] ?? ""}s`));
}

const ordinals = new Intl.PluralRules("en", { type: "ordinal" });
const ENDINGS: Record<Intl.LDMLPluralRule, string> = { zero: "th", one: "st", two: "nd", few: "rd", many: "th", other: "th" };

/** "1st", "22nd", "last day" */
export function dayOfMonthWords(day: number | "last"): string {
  return day === "last" ? "last day" : `${day}${ENDINGS[ordinals.select(day)]}`;
}

function cronWords(cron: string): string {
  const rhythm = readRhythm(cron);
  if (!rhythm) return `On the schedule ${cron}`;
  switch (rhythm.every) {
    case "hour":
      return rhythm.minute === 0 ? "Every hour" : `Every hour at ${rhythm.minute} minutes past`;
    case "day":
      return `Every day at ${rhythm.time}`;
    case "weekday":
      return `Weekdays at ${rhythm.time}`;
    case "week":
      return `${weekdayWords(rhythm.days)} at ${rhythm.time}`;
    case "month":
      return `On the ${dayOfMonthWords(rhythm.day)} of each month at ${rhythm.time}`;
  }
}

/** "every hour", "every 3 hours" */
export function everyWords(minutes: number): string {
  if (minutes % 1440 === 0) return minutes === 1440 ? "every day" : `every ${minutes / 1440} days`;
  if (minutes % 60 === 0) return minutes === 60 ? "every hour" : `every ${minutes / 60} hours`;
  return `every ${minutes} minutes`;
}

/** "Weekdays at 07:00", "When the page changes, looking every hour". A time elsewhere says where. */
export function triggerWords(trigger: Trigger, here = localZone()): string {
  switch (trigger.kind) {
    case "cron": {
      const words = cronWords(trigger.cron);
      return trigger.timezone === here ? words : `${words}, ${zoneWords(trigger.timezone)} time`;
    }
    case "once":
      return trigger.at ? `Once, ${future(trigger.at)}` : "Once";
    case "webhook":
      return "When another program calls";
    case "page_change":
      return `When the page changes, looking ${everyWords(trigger.every_minutes)}`;
  }
}
