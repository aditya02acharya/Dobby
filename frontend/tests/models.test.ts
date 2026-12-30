import { describe, expect, it } from "vitest";
import { newWorld } from "../fixtures/world.ts";
import { capabilityWords, contextWords, modelName, priceWords, whyNot } from "@/lib/models";

const { models, gateways, settings } = newWorld("usual");
const gateway = gateways[0]!;
const model = models[0]!;

describe("what is said of a model", () => {
  it("tells what was seen here from what was only said", () => {
    expect(capabilityWords(model)).toMatch(/^Tested here: tools/);
    expect(capabilityWords(model)).toContain("Said to do: reasoning.");
    expect(capabilityWords({ ...model, vision: { ...model.vision, value: null, provenance: "unknown" } })).toContain("Not known: images.");
  });

  it("does not take an unknown price for a free one", () => {
    expect(priceWords(model)).toBe("$3.00 in, $15.00 out");
    expect(priceWords({ ...model, output_usd_per_million: null })).toBe("Price not known");
    expect(priceWords({ ...model, input_usd_per_million: "0", output_usd_per_million: "0" })).toBe("Free");
    expect(contextWords({ ...model, context_tokens: null })).toMatch(/not known/);
  });

  it("refuses what the organisation leaves out, and a model without a price", () => {
    const { organisation } = settings;
    expect(whyNot(model, organisation, { allow_unknown_price: false }, gateway)).toBeNull();
    expect(whyNot(model, { ...organisation, allowed_models: ["other/model"] }, { allow_unknown_price: false }, gateway)).toMatch(/does not allow/);
    const priceless = { ...model, input_usd_per_million: null };
    expect(whyNot(priceless, organisation, { allow_unknown_price: false }, gateway)).toMatch(/price/);
    expect(whyNot(priceless, organisation, { allow_unknown_price: true }, gateway)).toBeNull();
  });

  it("refuses a gateway that may train on the data, unless Dobby asks it for providers that do not", () => {
    const { organisation } = settings;
    const trains = { ...gateway, no_training: false };
    expect(whyNot(model, organisation, { allow_unknown_price: false }, trains)).toMatch(/does not train/);
    expect(whyNot(model, organisation, { allow_unknown_price: false }, { ...trains, preset: "openrouter" })).toBeNull();
    expect(whyNot(model, { ...organisation, require_no_training: false }, { allow_unknown_price: false }, trains)).toBeNull();
  });

  it("falls back to the end of the reference", () => {
    expect(modelName("gw/vendor/some-model", [])).toBe("some-model");
  });
});
