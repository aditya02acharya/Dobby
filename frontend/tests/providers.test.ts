import { describe, expect, it } from "vitest";
import type { Gateway } from "@/api/contract";
import { addressOf, choose, draftOf, emptyDraft, fill, isKept, journeyOf, named, nameOf, problemsOf, writeOf } from "@/views/setup/gateways/draft";
import { hear } from "@/views/setup/gateways/heard";
import { isAddress, presetAt, takeApart } from "@/views/setup/gateways/paste";
import { stepsOf, trialOf, wantsNames } from "@/views/setup/gateways/trial";
import { recognise } from "../fixtures/recognise.ts";
import { companyGateways, gateways, models, presets } from "../fixtures/setup.ts";

// None of these keys is real.
const ANTHROPIC = "sk-ant-api03-made-up-for-a-test-9z8y";
const AWS_ID = "AKIAMADEUPFORATEST00";
const AWS_SECRET = "made/up+secret/of/forty/characters/0000";
const FILE = JSON.stringify({ type: "service_account", project_id: "calder", client_email: "dobby@calder.example", private_key: "none" });

const presetOf = (key: string | null) => named(presets, key)!;

/** As the page does it: taken apart, named by the server, filled in. */
function paste(text: string) {
  const pasted = takeApart(text);
  const guess = pasted.clue === "" ? null : recognise(pasted.clue);
  const draft = fill(emptyDraft, pasted, guess, presets);
  return { draft, heard: hear(pasted, draft.entered, guess, named(presets, draft.preset)), missing: draft.preset ? Object.keys(problemsOf(draft, presetOf(draft.preset), undefined)) : null };
}

describe("what was pasted", () => {
  it("is an address only when it has the form of one", () => {
    for (const each of ["https://a.example/v1", "models.example.com", "localhost:4000", "10.0.0.5:8000/v1"]) expect(isAddress(each)).toBe(true);
    for (const each of [ANTHROPIC, "AQ.Ab8RN6made-up-key-of-the-new-kind", "eyJhbGci.eyJpc3Mi.c2lnbmF0dXJlLW9mLWl0", "hello world", ""]) expect(isAddress(each)).toBe(false);
  });

  it("may be a key with its provider's own form", () => {
    const { draft, heard, missing } = paste(`  ${ANTHROPIC}\n`);
    expect(draft).toMatchObject({ preset: "anthropic", method: "key", address: null, entered: { api_key: ANTHROPIC } });
    expect(heard).toEqual({ message: "This looks like an Anthropic API key.", ending: "The key ends in 9z8y.", warning: "", given: ["api_key"] });
    expect(missing).toEqual(["noTraining"]); // nobody but the person can say it
  });

  it("asks for the region of a Bedrock key, and completes the address with it", () => {
    const { draft, missing } = paste("ABSKmadeupforatest==");
    expect(draft.entered.api_key).toBe("ABSKmadeupforatest==");
    expect(missing).toContain("place.region");
    const placed = { ...draft, place: { region: "eu-west-1" } };
    expect(addressOf(placed, presetOf("bedrock"))).toBe("https://bedrock-mantle.eu-west-1.api.aws/v1");
    expect(writeOf(placed, presetOf("bedrock"), "x")).toMatchObject({ base_url: "", place: { region: "eu-west-1" } });
  });

  it("may be both halves of an AWS key, in lines or side by side", () => {
    const lines = paste(`export AWS_ACCESS_KEY_ID=${AWS_ID}\nexport AWS_SECRET_ACCESS_KEY="${AWS_SECRET}"\nAWS_REGION=us-east-1`);
    expect(lines.draft).toMatchObject({ preset: "bedrock", method: "aws", place: { region: "us-east-1" }, entered: { access_key_id: AWS_ID, secret_access_key: AWS_SECRET } });
    expect(lines.missing).toEqual(["noTraining"]);
    expect(paste(`${AWS_ID},${AWS_SECRET}`).draft.entered).toMatchObject({ access_key_id: AWS_ID, secret_access_key: AWS_SECRET });
    expect(paste(AWS_ID).heard.warning).toMatch(/first of two parts/);
    expect(lines.heard).toMatchObject({ ending: "Its secret came with it.", warning: "" });
    expect(paste(AWS_ID).missing).toEqual(["place.region", "secret_access_key", "noTraining"]);
  });

  it("may be the file of a service account, which names its project", () => {
    const { draft, missing } = paste(FILE);
    expect(draft).toMatchObject({ preset: "vertex", method: "google", place: { project: "calder" } });
    expect(addressOf(draft, presetOf("vertex"))).toContain("/projects/calder/locations/global/");
    expect(missing).toEqual(["noTraining"]);
  });

  it("may be an address with its key", () => {
    const { draft, heard } = paste("https://caldervalley.openai.azure.com/ 0123456789abcdef0123456789abcdef");
    expect(draft).toMatchObject({ preset: "azure", address: "https://caldervalley.openai.azure.com/", entered: { api_key: "0123456789abcdef0123456789abcdef" } });
    expect(heard.message).toBe("This looks like an address of Azure OpenAI or Microsoft Foundry, with a key.");
  });

  it("is told by the name in front of it when the key has no form of its own", () => {
    const { draft, heard } = paste("MISTRAL_API_KEY=abcdefghijklmnop");
    expect(draft).toMatchObject({ preset: "mistral", entered: { api_key: "abcdefghijklmnop" } });
    expect(heard.message).toBe("It was called MISTRAL_API_KEY, so this looks like a key for Mistral.");
    expect(paste("AZURE_OPENAI_ENDPOINT=https://x.openai.azure.com/\nAZURE_OPENAI_API_KEY=abc").draft.preset).toBe("azure");
  });

  it("leaves the choice to the person when nobody can tell", () => {
    const { draft, heard } = paste("0123456789abcdef");
    expect(draft).toMatchObject({ preset: null, entered: { api_key: "0123456789abcdef" } });
    expect(heard.message).toMatch(/^Not sure whose this is/);
    // The key goes along to the service that is chosen.
    expect(choose(draft, "groq", presets)).toMatchObject({ preset: "groq", method: "key", entered: { api_key: "0123456789abcdef" } });
  });

  it("is not filled in when it cannot be used", () => {
    const { draft, heard } = paste("sk-ant-admin01-made-up");
    expect(draft).toMatchObject({ preset: "anthropic", entered: { api_key: "" } });
    expect(heard.warning).toMatch(/cannot call models/);
  });

  it("may be the secret of an application, for which the gateway is then asked", () => {
    const { draft } = paste("AZURE_TENANT_ID=calder.example\nAZURE_CLIENT_ID=0-1\nAZURE_CLIENT_SECRET=abc8Q~made-up-for-a-test");
    expect(draft).toMatchObject({ preset: null, method: "entra", entered: { tenant_id: "calder.example", client_id: "0-1", client_secret: "abc8Q~made-up-for-a-test" } });
    expect(choose(draft, "custom", presets).method).toBe("entra");
  });
});

describe("the service at an address", () => {
  it("is known for the clouds and for servers on one's own computer", () => {
    expect(presetAt("https://api.openai.com/v1", presets)).toBe("openai");
    expect(presetAt("https://calder.services.ai.azure.com", presets)).toBe("azure");
    expect(presetAt("https://bedrock-runtime.us-east-1.amazonaws.com", presets)).toBe("bedrock-runtime");
    expect(presetAt("https://europe-west1-aiplatform.googleapis.com/v1", presets)).toBe("vertex");
    expect(presetAt("localhost:11434", presets)).toBe("ollama");
    expect(presetAt("https://ai.caldervalley.example", presets)).toBeNull();
    expect(presetAt("https://openai.azure.com.evil.example", presets)).toBeNull();
  });
});

describe("choosing a service", () => {
  it("takes its usual way to sign in, and drops the address of the last one", () => {
    expect(choose(emptyDraft, "ollama", presets).method).toBe("none");
    expect(choose(emptyDraft, "vertex", presets).method).toBe("google");
    const openai = draftOf({ ...gateways[0]!, preset: "openai", base_url: "https://api.openai.com/v1/" }, presets);
    expect(choose(openai, "mistral", presets).address).toBeNull();
    expect(choose({ ...openai, preset: "custom", address: "https://ai.calder.example" }, "litellm", presets).address).toBe("https://ai.calder.example");
  });

  it("gives each gateway a name of its own", () => {
    const draft = choose(emptyDraft, "openai", presets);
    expect(nameOf(draft, presetOf("openai"), ["OpenAI"])).toBe("OpenAI 2");
    expect(nameOf({ ...draft, name: " Mine " }, presetOf("openai"), [])).toBe("Mine");
    expect(nameOf({ ...emptyDraft, address: "https://ai.calder.example/v1" }, presetOf("custom"), [])).toBe("ai.calder.example");
  });
});

describe("a stored secret", () => {
  const company = companyGateways[0]!;
  const draft = draftOf(company, presets);
  const custom = presetOf("custom");
  const kept = (part: object, entered: object = {}, stored: Gateway = company) => isKept({ ...draft, ...part, entered: { ...draft.entered, ...entered } }, custom, stored);

  it("stays with the same server and the same owner", () => {
    expect(kept({})).toBe(true);
    expect(kept({ address: "https://ai.caldervalley.example/other/v1" })).toBe(true);
    expect(kept({}, { client_id: "another" })).toBe(true);
    expect(kept({ address: "http://ai.caldervalley.example/openai/v1" })).toBe(false);
    expect(kept({ address: "https://elsewhere.example/openai/v1" })).toBe(false);
    expect(kept({}, { cloud: "china" })).toBe(false);
    expect(kept({ method: "key" })).toBe(false);
  });

  it("is sent as null, and never as an empty text", () => {
    const write = writeOf(draft, custom, "Company gateway");
    expect(write.sign_in).toMatchObject({ method: "entra", tenant_id: "caldervalley.example", client_secret: null, certificate: null });
    expect(write.secret_headers).toEqual({ "Ocp-Apim-Subscription-Key": null });
    expect(write.api_key).toBeNull();
    expect(problemsOf(draft, custom, company)).toEqual({});
    expect(problemsOf({ ...draft, address: "https://elsewhere.example/v1" }, custom, company)).toMatchObject({ client_secret: expect.any(String), secretHeaders: expect.any(String) });
  });
});

describe("where a secret goes", () => {
  it("is said for every way to sign in", () => {
    expect(journeyOf(paste(ANTHROPIC).draft, presetOf("anthropic"))).toBe("The key goes to api.anthropic.com, and nowhere else.");
    expect(journeyOf(paste(FILE).draft, presetOf("vertex"))).toMatch(/The private key is not sent\.$/);
    expect(journeyOf(draftOf(companyGateways[0]!, presets), presetOf("custom"))).toBe(
      "Dobby gets a token from login.microsoftonline.com and sends that to ai.caldervalley.example. The secret goes only to login.microsoftonline.com.",
    );
  });
});

describe("what a test found", () => {
  const model = models[0]!;

  it("is told step by step", () => {
    expect(stepsOf(companyGateways[0]!).map((each) => each.words)).toEqual(["Entra gave a token, valid for 61 minutes.", "The gateway accepted it.", "14 models found."]);
    expect(trialOf(model).map((each) => each.works)).toEqual([true, true, true]);
  });

  it("does not take the gateway's word for a finding", () => {
    const failed = { ...model, tools: { ...model.tools, provenance: "gateway" as const }, probe_notes: ["The test ended early. It has no such deployment."] };
    expect(trialOf(failed)).toEqual([{ works: false, words: "It has no such deployment." }]);
  });

  it("knows who has to name the models", () => {
    const azure = { ...gateways[0]!, preset: "azure", model_count: 2 };
    expect(wantsNames(azure, presetOf("azure"))).toBe(true);
    expect(wantsNames(gateways[0]!, presetOf("litellm"))).toBe(false);
    expect(wantsNames({ ...azure, status: "error" }, presetOf("azure"))).toBe(false);
  });
});
