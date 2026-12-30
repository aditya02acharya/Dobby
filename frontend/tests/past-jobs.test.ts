import { describe, expect, it } from "vitest";
import type { JobCard } from "@/api/contract";
import { isToday, pastDay } from "@/lib/time";
import { runsTogether } from "@/views/archive/months";

const NOW = "2026-12-30T10:40:00Z";
const job = (id: string, standing_id: string | null = null) => ({ id, standing_id }) as JobCard;

describe("runsTogether", () => {
  it("makes one entry of the runs of one standing work, where the latest one is", () => {
    const entries = runsTogether([job("a"), job("run3", "sw_1"), job("b"), job("other", "sw_2"), job("run2", "sw_1"), job("run1", "sw_1")]);
    expect(entries.map((entry) => entry.map(({ id }) => id))).toEqual([["a"], ["run3", "run2", "run1"], ["b"], ["other"]]);
  });

  it("never joins jobs that belong to no standing work", () => {
    expect(runsTogether([job("a"), job("b")])).toHaveLength(2);
  });
});

describe("a day in a list", () => {
  it.each([
    ["2026-12-30T09:31:00Z", "09:31"],
    ["2026-12-29T17:52:00Z", "yesterday"],
    ["2026-12-28T06:30:00Z", "28 December"],
  ])("says when %s was", (moment, words) => expect(pastDay(moment, NOW)).toBe(words));

  it("knows today from tomorrow, however near", () => {
    expect(isToday("2026-12-30T23:59:00Z", NOW)).toBe(true);
    expect(isToday("2026-12-31T00:01:00Z", NOW)).toBe(false);
  });
});
