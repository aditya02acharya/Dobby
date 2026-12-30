import { describe, expect, it } from "vitest";
import { unsetLimits } from "../fixtures/build.ts";
import { newWorld } from "../fixtures/world.ts";
import { endWords, statedLimits, tellsWords, writeOf } from "@/lib/standing";
import { inOrder } from "@/views/standing/Timetable";
import { curlFor } from "@/views/standing/Hook";

const { standing, people } = newWorld("usual");

describe("standing work", () => {
  it("sends back only the limits that somebody set", () => {
    expect(statedLimits(unsetLimits)).toEqual({});
    expect(statedLimits({ ...unsetLimits, budget_usd: "1.00", source_mode: "supplied_only" })).toEqual({ budget_usd: "1.00", source_mode: "supplied_only" });
  });

  it("goes back to the server without what the server adds", () => {
    const hook = standing.find((each) => each.trigger.kind === "webhook")!;
    const back = writeOf(hook);
    expect(back.trigger).not.toHaveProperty("hook_path");
    expect(back).not.toHaveProperty("runs");
    expect(back.max_runs).toBe(hook.max_runs);
  });

  it("names who is told, the reader first", () => {
    const [me, other] = [people[0]!, people[1]!];
    expect(tellsWords({ recipients: [], notify: "always" }, people, me)).toMatch(/^You, /);
    expect(tellsWords({ recipients: [other.id, me.id], notify: "always" }, people, me)).toMatch(new RegExp(`^You and ${other.name}, `));
  });

  it("says when it ends", () => {
    expect(endWords({ ends_at: null, max_runs: null })).toBe("When you stop it");
    expect(endWords({ ends_at: null, max_runs: 1 })).toBe("After 1 run");
  });

  it("lists what runs next first and what is off last", () => {
    const order = inOrder(standing);
    const times = order.filter((each) => each.active && each.next_run_at).map((each) => each.next_run_at!);
    expect(times).toEqual(times.toSorted());
    expect(order.at(-1)!.active).toBe(false);
  });

  it("gives a command that sends JSON", () => {
    expect(curlFor("https://dobby.example/api/hooks/abc")).toContain("curl -X POST 'https://dobby.example/api/hooks/abc'");
    expect(JSON.parse(/-d '(.+)'/.exec(curlFor("https://a.example"))![1]!)).toEqual({ text: "A first try" });
  });
});
