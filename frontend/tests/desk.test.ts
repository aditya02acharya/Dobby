import { describe, expect, it } from "vitest";
import type { Attention, JobDetail } from "@/api/contract";
import { daySpend, headline } from "@/views/desk/headline";
import { largerBudget, longerWork, reachedLimit } from "@/views/desk/needs/limit";

const facts = (spent: string, limit: string | null, worked: number, most: number | null) =>
  ({ spend: { spent_usd: spent, limit_usd: limit }, time: { working_seconds: worked, working_limit_seconds: most } }) as unknown as JobDetail;

describe("the headline", () => {
  it("counts what needs the person, and nothing else", () => {
    const need = {} as Attention;
    expect(headline({ attention: [] })).toBe("Nothing needs you.");
    expect(headline({ attention: [need] })).toBe("One thing needs you.");
    expect(headline({ attention: [need, need] })).toBe("Two things need you.");
  });

  it("speaks of the day's money only when most of it is spent", () => {
    expect(daySpend({ day_spent_usd: "18.42", day_limit_usd: null })).toBe("");
    expect(daySpend({ day_spent_usd: "95.99", day_limit_usd: "120.00" })).toBe("");
    expect(daySpend({ day_spent_usd: "96", day_limit_usd: "120.00" })).toBe("$96.00 of $120.00 spent today.");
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
