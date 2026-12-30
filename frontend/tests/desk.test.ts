import { describe, expect, it } from "vitest";
import type { Attention, JobCard, JobDetail, LaneSegment } from "@/api/contract";
import { daySpend, headline } from "@/views/desk/headline";
import { largerBudget, longerWork, reachedLimit } from "@/views/desk/needs/limit";
import { axisFor, beganBefore, inOrder, laneWords, place, standingStill, stretches } from "@/views/desk/stringline";

const NOW = Date.parse("2026-12-30T10:40:00Z");
const at = (time: string) => `2026-12-30T${time}:00Z`;
const segment = (state: LaneSegment["state"], start: string, end: string | null): LaneSegment => ({ state, start, end });
const lane = (...segments: LaneSegment[]) => ({ lane: segments, deadline_at: null });
const need = (blocking: boolean) => ({ blocking }) as Attention;
const facts = (spent: string, limit: string | null, worked: number, most: number | null) =>
  ({ spend: { spent_usd: spent, limit_usd: limit }, time: { working_seconds: worked, working_limit_seconds: most } }) as unknown as JobDetail;

describe("the stringline", () => {
  const working = lane(segment("working", at("09:00"), null));
  const waits = lane(segment("working", at("08:00"), at("10:14")), segment("waiting", at("10:14"), null));
  const old = lane(segment("working", "2026-12-28T09:00:00Z", at("10:00")), segment("paused", at("10:00"), null));

  it("puts now on the axis, and every drawn part inside it", () => {
    const axis = axisFor([working, waits, old], NOW, 8);
    expect(place(axis, NOW)).toBeGreaterThan(50);
    for (const each of [working, waits, old].flatMap(({ lane: those }) => stretches(those, axis))) {
      expect(each.from).toBeGreaterThanOrEqual(axis.from);
      expect(each.until).toBeLessThanOrEqual(axis.now);
    }
  });

  it("draws no more ticks than there is room for", () => {
    expect(axisFor([old], NOW, 5).ticks.length).toBeLessThanOrEqual(5);
  });

  it("says since when a job stands still, and nothing for one that works", () => {
    expect(standingStill(waits.lane, NOW)).toBe("waiting since 10:14");
    expect(standingStill(working.lane, NOW)).toBeNull();
    expect(standingStill([], NOW)).toBeNull();
  });

  it("says that a job began before the axis does", () => {
    const axis = axisFor([old], NOW, 8);
    expect(beganBefore(old.lane, axis)).toBe("since 28 December");
    expect(beganBefore(working.lane, axis)).toBeNull();
  });

  it("orders the lanes by when they began, and those that have not come last", () => {
    const axis = axisFor([working, waits], NOW, 8);
    expect(inOrder([lane(), working, waits] as Pick<JobCard, "lane">[], axis)).toEqual([waits, working, lane()]);
  });

  it("tells the whole lane in words", () => {
    expect(laneWords(waits.lane, NOW)).toBe("It worked from 08:00 to 10:14 and waited for an answer from 10:14 until now.");
    expect(laneWords([], NOW)).toBe("It has not begun.");
  });
});

describe("the headline", () => {
  const job = {} as JobCard;

  it("counts what needs the person before what runs", () => {
    expect(headline({ attention: [], running: [] })).toBe("Nothing needs you.");
    expect(headline({ attention: [], running: [job] })).toBe("Nothing needs you. One job is under way.");
    expect(headline({ attention: [need(true), need(false)], running: [job] })).toMatch(/^Two things need you\./);
  });

  it("compares the day with its limit", () => {
    expect(daySpend({ day_spent_usd: "0", day_limit_usd: null })).toBe("Nothing spent today.");
    expect(daySpend({ day_spent_usd: "18.42", day_limit_usd: "120.00" })).toBe("$18.42 spent today, of at most $120.00.");
    expect(daySpend({ day_spent_usd: "120.00", day_limit_usd: "120.00" })).toMatch(/is spent/);
  });
});

describe("a job at its limit", () => {
  it("tells time from money and from the day", () => {
    expect(reachedLimit(facts("1", "6", 3600, 3600), "limit")).toBe("time");
    expect(reachedLimit(facts("6", "6", 10, 3600), "limit")).toBe("money");
    expect(reachedLimit(facts("1", "6", 10, 3600), "day_limit")).toBe("day");
  });

  it("offers more than there was, and never more than is allowed", () => {
    expect(Number(largerBudget(facts("8", "8", 0, null), null, "40.00"))).toBe(12);
    expect(Number(largerBudget(facts("38", "38", 0, null), null, "40.00"))).toBe(40);
    expect(longerWork(facts("1", "6", 3600, 3600))).toBe(90);
  });
});
