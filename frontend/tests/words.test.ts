import { describe, expect, it } from "vitest";
import { stampWords } from "@/components/Stamp";
import { claimStanding, passageWords } from "@/lib/evidence";
import { placeNotes } from "@/lib/margin";
import { formatMoney, percentOf, readMoney } from "@/lib/money";
import { triggerWords } from "@/lib/schedule";
import { ago, duration, future, past } from "@/lib/time";
import { asWritten } from "@/lib/findWords";
import { sameTitles } from "@/lib/titles";
import { askWords, nowWords, phrase } from "@/lib/words";
import { check, passage } from "../fixtures/build.ts";
import { standing } from "../fixtures/standing.ts";

const NOW = "2026-12-30T10:40:00Z";

describe("time", () => {
  it.each([
    ["2026-12-30T10:21:00Z", "10:21"],
    ["2026-12-29T17:52:00Z", "yesterday at 17:52"],
    ["2026-12-28T06:30:00Z", "28 December, 06:30"],
    ["2025-12-28T06:30:00Z", "28 December 2025, 06:30"],
  ])("says when %s was", (moment, words) => expect(past(moment, NOW)).toBe(words));

  it.each([
    ["2026-12-30T17:00:00Z", "today at 17:00"],
    ["2026-12-31T09:00:00Z", "tomorrow at 09:00"],
    ["2027-01-07T12:00:00Z", "Thu 7 January, 12:00"],
  ])("says when %s will be", (moment, words) => expect(future(moment, NOW)).toBe(words));

  it("says how long ago", () => {
    expect(ago("2026-12-30T10:39:40Z", NOW)).toBe("just now");
    expect(ago("2026-12-30T10:39:00Z", NOW)).toBe("1 minute ago");
    expect(ago("2026-12-28T10:39:00Z", NOW)).toBe("2 days ago");
  });

  it("says how long", () => {
    expect([0, 20, 1_560, 6_480, 10_800].map(duration)).toEqual(["0 min", "under a minute", "26 min", "1 h 48 min", "3 h"]);
  });
});

describe("an action as a question", () => {
  it.each([
    ["email", "Email “Figures” to clerk@council.example", "Email “Figures” to clerk@council.example?"],
    ["web_request", "POST to api.example", "Send a POST to api.example?"],
    ["mcp", "order_part in Fleet register", "Use order_part in Fleet register?"],
    ["open_page", "Open a page on news.example", "Open a page on news.example?"],
    ["something_new", "Do it", "Do it?"],
  ])("names a %s by its title", (tool, title, words) => expect(askWords({ tool, title })).toBe(words));

  it("fits a phrase that came as a sentence into one of ours", () => expect(phrase("Only the buses.")).toBe("Only the buses"));
});

describe("money", () => {
  it("shows cents, and more when a cent would hide the amount", () => {
    expect(formatMoney("5.8400")).toBe("$5.84");
    expect(formatMoney("0")).toBe("$0.00");
    expect(formatMoney("0.0021")).not.toBe("$0.00");
  });

  it("reads what people type", () => {
    expect(Number(readMoney("$12"))).toBe(12);
    expect(readMoney("twelve")).toBeNull();
    expect(readMoney("-1")).toBeNull();
  });

  it("never fills a bar past its end", () => {
    expect(percentOf("15", "12")).toBe(100);
    expect(percentOf("1", null)).toBe(0);
    expect(percentOf("1", "0")).toBe(100);
  });
});

describe("evidence", () => {
  it("keeps where a passage is apart from what it supports", () => {
    expect(passageWords(passage(1, "a", { located: "near" }))).toBe("Near match only, and supports the claim");
    expect(claimStanding({ evidence: [passage(1, "a", { located: "near" })] })).toBe("partial");
    expect(claimStanding({ evidence: [passage(1, "a", { support: "not_judged" })] })).toBe("unjudged");
  });

  it("lets a contradiction outweigh support", () => {
    const evidence = [passage(1, "a"), passage(1, "b", { support: "contradicted" })];
    expect(claimStanding({ evidence })).toBe("wrong");
  });
});

describe("stamp", () => {
  const job = { status: "running", gaps: 0, failed_checks: 0 } as const;

  it("names the worst first", () => {
    const checks = [check("a", 1, "", "not_run"), check("b", 1, "", "failed"), check("c", 1, "", "running"), check("d", 1, "", "passed")];
    expect(stampWords({ ...job, checks })).toBe("Not finished: 1 failed, 2 to run");
  });

  it("does not count checks that are not required", () => {
    expect(stampWords({ ...job, checks: [check("a", 1, "", "failed", { required: false })] })).toBe("Not finished");
  });

  it("counts gaps", () => {
    expect(stampWords({ status: "partial", gaps: 1, failed_checks: 0 })).toBe("Partial: 1 gap");
    expect(stampWords({ status: "complete", gaps: 0, failed_checks: 0 })).toBe("Complete");
  });
});

describe("schedule", () => {
  it("reads the common shapes aloud", () => {
    expect(standing.map((each) => triggerWords(each.trigger, "Europe/London"))).toEqual([
      "Weekdays at 07:00",
      "Mondays at 06:30",
      "When the page changes, looking every 3 hours",
      "When another program calls",
    ]);
  });

  it("shows a line it cannot read as it is", () => {
    const trigger = { ...standing[0]!.trigger, cron: "*/7 3-5 * * 2" };
    expect(triggerWords(trigger, "Europe/London")).toBe("On the schedule */7 3-5 * * 2");
  });
});

describe("placeNotes", () => {
  const notes = [
    { id: "a", anchor: 10, height: 50 },
    { id: "b", anchor: 20, height: 50 },
    { id: "c", anchor: 200, height: 50 },
  ];

  it("keeps notes apart and in order", () => {
    const tops = placeNotes(notes, null);
    expect([tops.get("a"), tops.get("b"), tops.get("c")]).toEqual([10, 72, 200]);
  });

  it("puts the current note level with its passage when there is room above", () => {
    const tops = placeNotes(notes, "c");
    expect(tops.get("c")).toBe(200);
    expect(tops.get("b")! - tops.get("a")!).toBeGreaterThanOrEqual(62);
    expect(Math.min(...tops.values())).toBeGreaterThanOrEqual(0);
  });
});

describe("what a job is doing", () => {
  it("is what it said last", () => {
    expect(nowWords({ status: "running", activity: "Reading the offer" }, "Reading the plan")).toBe("Reading the plan");
    expect(nowWords({ status: "running", activity: "Reading the offer" })).toBe("Reading the offer");
    expect(nowWords({ status: "queued", activity: "" })).toBe("Waiting to start");
  });

  it("is who or what paused it, and not its last step", () => {
    expect(nowWords({ status: "paused", activity: "Paused by Ann." }, "Reading the plan")).toBe("Paused by Ann.");
    expect(nowWords({ status: "paused", activity: "" }, "Reading the plan")).toBe("Paused");
  });
});

describe("words selected on the sheet, as the file has them", () => {
  const text = "# Buses\n\nOnly **104** run.[^c1] The rest waits.\n\n- One waits for a charger\n\n| Depot | Buses |\n|---|---|\n| North | 12 |\n";

  it.each([
    ["Only 104 run. The rest waits.", "Only **104** run.[^c1] The rest waits."],
    ["est wai", "rest waits"],
    ["104", "104"],
    ["The rest waits.\n\nOne waits", "The rest waits.\nOne waits"],
    ["Depot\tBuses\nNorth\t12", "Depot | Buses\nNorth | 12"],
  ])("finds %j", (selected, written) => expect(asWritten(text, selected)).toBe(written));

  it.each(["Words that are not there", "Buses\nand trams", " "])("does not find %j", (selected) => expect(asWritten(text, selected)).toBeNull());
});

it("tells jobs of the same title apart by when they were asked for, and no others", () => {
  const jobs = ["Briefing", "Lease", "Briefing"].map((title, id) => ({ id: String(id), title, created_at: `2026-12-30T10:0${id}:00Z` }));
  const asked = sameTitles(jobs);
  expect([...asked]).toEqual([["0", "2026-12-30T10:00:00Z"], ["2", "2026-12-30T10:02:00Z"]]);
});
