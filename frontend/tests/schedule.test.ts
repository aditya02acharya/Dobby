import { describe, expect, it } from "vitest";
import { nextRuns, readCron } from "@/lib/cron";
import { readRhythm, readTime, writeRhythm } from "@/lib/schedule";
import { momentsOf } from "@/lib/zones";

const runs = (line: string, zone: string, after: string, count = 3) =>
  nextRuns(readCron(line)!, zone, Date.parse(after), count).map((moment) => new Date(moment).toISOString().slice(0, 16));

describe("rhythms", () => {
  it.each(["0 * * * *", "30 6 * * *", "0 9 * * 1-5", "30 6 * * 1", "0 8 * * 0,3", "0 7 15 * *", "0 7 L * *"])("says and writes %s", (cron) => {
    expect(writeRhythm(readRhythm(cron)!)).toBe(cron);
  });

  it.each(["*/5 * * * *", "0 9 1 1 *", "0 9 1 * 1", "0 9-17 * * *"])("leaves %s as a cron line", (cron) => {
    expect(readRhythm(cron)).toBeNull();
  });

  it("reads times as people write them", () => {
    expect(["9", "9:30", "0930", "9.30 pm", "12am", "23:59"].map(readTime)).toEqual(["09:00", "09:30", "09:30", "21:30", "00:00", "23:59"]);
    expect(["24:00", "9:75", "13pm", "noon", ""].map(readTime)).toEqual([null, null, null, null, null]);
  });
});

describe("the next runs", () => {
  it("counts in the zone of the schedule", () => {
    expect(runs("0 9 * * 1-5", "Europe/London", "2026-12-31T10:00:00Z")).toEqual(["2027-01-01T09:00", "2027-01-04T09:00", "2027-01-05T09:00"]);
    expect(runs("0 9 * * *", "Asia/Kolkata", "2026-12-31T10:00:00Z", 1)).toEqual(["2027-01-01T03:30"]);
  });

  it("runs once, right after the gap, when the clocks go forward over it", () => {
    // 01:30 does not exist in London on 28 March 2027.
    expect(runs("30 1 * * *", "Europe/London", "2027-03-27T12:00:00Z", 2)).toEqual(["2027-03-28T01:00", "2027-03-29T00:30"]);
  });

  it("does not run twice when the clocks go back over it", () => {
    expect(runs("30 1 * * *", "Europe/London", "2027-10-30T12:00:00Z", 2)).toEqual(["2027-10-31T00:30", "2027-11-01T01:30"]);
    expect(momentsOf({ year: 2027, month: 10, day: 31, hour: 1, minute: 30 }, "Europe/London")).toHaveLength(2);
  });

  it("knows the last day of the month, names, and either of two days", () => {
    expect(runs("0 8 L * *", "UTC", "2027-01-15T00:00:00Z", 2)).toEqual(["2027-01-31T08:00", "2027-02-28T08:00"]);
    expect(runs("0 8 * feb mon", "UTC", "2027-01-15T00:00:00Z", 1)).toEqual(["2027-02-01T08:00"]);
    expect(runs("0 8 13 * 5", "UTC", "2027-01-09T00:00:00Z", 2)).toEqual(["2027-01-13T08:00", "2027-01-15T08:00"]);
  });

  it.each(["", "* * * *", "60 * * * *", "0 9 * * 8", "0 9 5-1 * *", "a b c d e"])("refuses “%s”", (line) => {
    expect(readCron(line)).toBeNull();
  });
});
