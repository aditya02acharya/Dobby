import { describe, expect, it } from "vitest";
import { hostOf, readSites } from "@/lib/sites";
import { readHeaders, writeHeaders } from "@/views/setup/gateways/address";
import { narrower } from "@/lib/limits";
import { readAmount, readWhole, within } from "@/views/setup/limits/bounds";
import { parameterChanges, parametersOf } from "@/views/setup/connections/schema";
import { evidence, inOrder, isKnown, standingOf } from "@/views/setup/models/ability";
import { models, settings } from "../fixtures/setup.ts";

describe("limits", () => {
  it("offer a job only what the organisation leaves open", () => {
    expect(within("allow")).toEqual(["allow", "ask", "deny"]);
    expect(within("ask")).toEqual(["ask", "deny"]);
    expect(within("deny")).toEqual(["deny"]);
    expect(narrower("allow", "ask")).toBe("ask");
    expect(narrower("deny", "ask")).toBe("deny");
  });

  it("read amounts and numbers, and say what is wrong with others", () => {
    expect(readAmount()("$1,200.50")).toEqual({ value: "1200.50" });
    expect(readAmount()(" ")).toEqual({ value: "" });
    expect(readAmount()("a lot")).toEqual({ problem: "Write an amount, such as 12.00." });
    expect(readAmount("40")("41")).toEqual({ problem: "Your organisation allows at most $40.00." });
    expect(readWhole(1, 8, "jobs")("3")).toEqual({ value: "3" });
    expect(readWhole(1, 8, "jobs")("9")).toEqual({ problem: "Write a number of jobs from 1 to 8." });
    expect(readWhole(1, 8, "jobs")("2.5")).toHaveProperty("problem");
    expect(readWhole(1, 3650, "days", true)("")).toEqual({ value: "" });
  });

  it("read sites as people paste them", () => {
    expect(readSites("https://www.Example.com/news?x=1\nexample.com, bücher.example")).toEqual({ sites: ["example.com", "bücher.example"] });
    expect(readSites("example.com\nnot a site")).toEqual({ problem: "This does not look like a site: not" });
    expect(readSites("")).toEqual({ sites: [] });
  });
});

describe("a gateway's address", () => {
  it("names the place that a key would go to", () => {
    expect(hostOf("models.example/v1")).toBe(hostOf("https://models.example/v2/chat/completions"));
    expect(hostOf("http://localhost:4000")).toBe("localhost:4000");
    expect(hostOf("http://")).toBe("");
  });

  it("takes headers line by line", () => {
    const text = "X-Title: Dobby\nX-Team: a: b";
    expect(readHeaders(text)).toEqual({ headers: { "X-Title": "Dobby", "X-Team": "a: b" } });
    expect(writeHeaders({ "X-Title": "Dobby", "X-Team": "a: b" })).toBe(text);
    expect(readHeaders("X-Title: Dobby\nnonsense")).toEqual({ problem: "Write a name, a colon and a value. This line is different: nonsense" });
  });
});

describe("what a model can do", () => {
  it("keeps what was said apart from what was found", () => {
    expect(evidence({ value: false, provenance: "probe", said: true, said_by: "gateway", note: "" })).toEqual({ said: "Yes", found: "No", disagree: true });
    expect(evidence({ value: true, provenance: "gateway", said: true, said_by: "gateway", note: "" })).toEqual({ said: "Yes", found: null, disagree: false });
    expect(standingOf({ value: null, provenance: "unknown", said: null, said_by: "unknown", note: "" })).toBe("unknown");
  });

  it("lists the models with a role first and those that are switched off last", () => {
    const order = inOrder(models, settings).map((each) => each.ref);
    expect(order.slice(0, 2)).toEqual([settings.default_model, settings.review_model]);
    expect(models.find((each) => each.ref === order.at(-1))!.enabled).toBe(false);
    expect(order).toHaveLength(models.length);
  });
});

describe("what a tool is given", () => {
  const schema = {
    type: "object",
    properties: { number: { type: "string", description: "Fleet number" }, level: { enum: ["low", "high"] }, days: { type: "array", items: { format: "date", type: "string" } }, odd: true },
    required: ["number"],
  };

  it("is put in words, however unusual the schema", () => {
    expect(parametersOf(schema)).toEqual([
      { name: "number", kind: "text", required: true, description: "Fleet number" },
      { name: "level", kind: "one of low, high", required: false, description: "" },
      { name: "days", kind: "a list of dates", required: false, description: "" },
      { name: "odd", kind: "any value", required: false, description: "" },
    ]);
    expect(parametersOf({})).toEqual([]);
  });

  it("is compared one parameter at a time", () => {
    const { number, level } = schema.properties;
    const after = { ...schema, properties: { number, level, notify: { type: "string" } }, required: ["number", "level"] };
    expect(parameterChanges(JSON.stringify(schema), JSON.stringify(after))).toEqual([
      { name: "level", before: "one of low, high (optional)", after: "one of low, high" },
      { name: "notify", before: "", after: "text (optional)" },
      { name: "days", before: "a list of dates (optional)", after: "" },
      { name: "odd", before: "any value (optional)", after: "" },
    ]);
  });

  it("leaves a difference it cannot put in words to the texts themselves", () => {
    expect(parameterChanges(JSON.stringify(schema), JSON.stringify({ ...schema, additionalProperties: false }))).toEqual([]);
    expect(parameterChanges("{", "[]")).toEqual([]);
  });
});

describe("isKnown", () => {
  const [model] = models;
  const none = { ...settings, default_model: null, review_model: null };

  it("is a model somebody uses, or tested and left on", () => {
    expect(isKnown({ ...model!, probed_at: null }, none)).toBe(false);
    expect(isKnown({ ...model!, probed_at: null, enabled: false }, { ...none, review_model: model!.ref })).toBe(true);
    expect(isKnown({ ...model!, enabled: true, probed_at: "2026-12-30T10:00:00Z" }, none)).toBe(true);
    expect(isKnown({ ...model!, enabled: false, probed_at: "2026-12-30T10:00:00Z" }, none)).toBe(false);
  });
});
