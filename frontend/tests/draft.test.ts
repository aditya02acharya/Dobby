import { beforeEach, describe, expect, it } from "vitest";
import { linesOf } from "@/lib/brief";
import { firstPlan } from "@/lib/standing";
import { blank, changeDraft, claimDraft, clearDraft, currentDraft, isBlank, jobFrom, standingFrom, titleFrom } from "@/views/new-job/draft";

describe("the draft of a job", () => {
  beforeEach(() => {
    claimDraft("ada");
    clearDraft();
  });

  it("is kept for the person who wrote it, and for nobody else", () => {
    changeDraft({ lines: linesOf("A private letter") });
    claimDraft("ada");
    expect(isBlank(currentDraft())).toBe(false);
    claimDraft("ben");
    expect(isBlank(currentDraft())).toBe(true);
  });

  it("sends no limits when none were set", () => {
    expect(jobFrom({ ...blank(), lines: linesOf("One\n\nTwo") }, [])).toMatchObject({ limits: null, model: null, materials: [] });
    expect(jobFrom({ ...blank(), limits: { budget_usd: "3.00" } }, []).limits).toEqual({ budget_usd: "3.00" });
  });

  it("keeps a deadline only for work that runs once", () => {
    const draft = { ...blank(), lines: linesOf("Watch the tariff"), limits: { deadline_at: "2027-01-08T12:00:00Z", budget_usd: "1.00" } };
    const plan = firstPlan("Europe/London");
    expect(standingFrom(draft, plan).limits).toEqual({ budget_usd: "1.00" });
    expect(standingFrom(draft, { ...plan, trigger: { kind: "once", at: "2027-01-07T12:00:00Z" } }).limits).toEqual(draft.limits);
  });

  it("names standing work after its first line, cut between words", () => {
    expect(standingFrom({ ...blank(), lines: linesOf("Watch the tariff\nTell me") }, firstPlan("UTC")).title).toBe("Watch the tariff");
    const long = titleFrom(linesOf("word ".repeat(40)));
    expect(long.length).toBeLessThanOrEqual(81);
    expect(long).toMatch(/word…$/);
  });
});
