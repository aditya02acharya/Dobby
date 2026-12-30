import type { Gateway, GatewayPreset, GatewaySignIn, GatewayWrite, ModelInfo } from "../src/api/contract.ts";
import { demoModel, models, presets, REFUSED_CLIENT, signIn, unreachableInDocker } from "./setup.ts";
import { Refusal } from "./refusal.ts";
import type { World } from "./world.ts";

// Adding a gateway stores it, tries it, and lists its models. A secret that contains "wrong" or "old"
// fails, and so do AgentRouter, which does not know Dobby, a server on localhost, which is the
// container itself, an AWS region that does not exist, and Ollama, which nobody has started.

const presetOf = (key: string | undefined) => presets.find((each) => each.key === key) ?? presets.find((each) => each.key === "custom")!;

const failed = (status_detail: string) => ({ status: "error", status_detail });

function outcomeOf(gateway: Gateway, { api_key: key, sign_in: way }: GatewayWrite): Pick<Gateway, "status" | "status_detail"> {
  const { name, preset, base_url: address } = gateway;
  if (key?.includes("wrong")) return failed(`${name} did not accept the key. Enter it again. ${name} says: "invalid api key"`);
  if (way?.client_secret?.includes("old")) {
    return failed("Microsoft Entra ID gave no token: The client secret has ended. Create a new one in Entra and enter it. (AADSTS7000222)");
  }
  if (address.includes("agentrouter.org")) return failed(REFUSED_CLIENT);
  if (/bedrock\S*\.(?!us-east-1|eu-west-1)[a-z0-9-]+\.(api\.aws|amazonaws)/.test(address)) {
    return failed(`Dobby cannot reach ${name} at ${address} (there is no such host). Check the region in the address: AWS may not serve these models there.`);
  }
  if (/\/\/(localhost|127\.0\.0\.1)\b/.test(address)) return failed(unreachableInDocker(name, address));
  if (preset === "ollama") return failed("Nothing answered at this address. Start Ollama, then test it again.");
  return { status: "ok", status_detail: remarks[preset] ?? "" };
}

const remarks: Record<string, string> = {
  azure: "It does not say which models you have deployed. Add the models you use by name under Models of the deployment.",
  vertex: "It lists no models. Add the models you use by name under Models. The first call will show whether they work.",
  "bedrock-runtime": "It lists no models. Add the models you use by name under Models. The first call will show whether they work.",
};

function addressOf({ base_url: given = "", place = {} }: GatewayWrite, preset: GatewayPreset): string {
  if (given) return given;
  return preset.base_url.replaceAll(/\{(\w+)\}/g, (_, name: string) => place[name] || (name === "project" ? "calder-valley-321" : ""));
}

function signInOf(before: GatewaySignIn, { sign_in: way, api_key: key }: GatewayWrite, now: string): GatewaySignIn {
  if (!way) return key ? signIn({ method: "key" }) : before;
  const { method, client_secret, certificate, service_account: file, ...shown } = way;
  const { secret_access_key: _, session_token: __, ...open } = shown;
  if (method === "entra" && !client_secret && !certificate && before.method !== "entra") {
    throw new Refusal(422, "invalid", "Enter the client secret, or a certificate with its private key.");
  }
  const renews = method === "entra" || method === "oauth" || method === "google";
  const token = renews ? { renews, renewed_at: now, renewal_works: true, valid_minutes: method === "entra" ? 61 : 60 } : {};
  const account = file ? (JSON.parse(file) as { client_email: string }).client_email : before.account;
  return signIn({ ...open, ...token, method, cloud: method === "entra" ? (way.cloud ?? "public") : null, account, uses_certificate: Boolean(certificate) });
}

function testedOf({ sign_in: way, preset, model_count: count }: Gateway): string {
  const who = { entra: "Entra", google: "Google", oauth: "The token server" }[way.method as "entra"];
  const steps = who ? [`${who} gave a token, valid for ${way.valid_minutes} minutes.`] : [];
  if (preset !== "vertex" && preset !== "bedrock-runtime") steps.push(who ? "The gateway accepted it." : "The gateway answers.");
  if (presetOf(preset).lists_models) steps.push(`${count} models found.`);
  return steps.join(" ");
}

export function tryGateway(world: World, gateway: Gateway, wanted: GatewayWrite, now: string): Gateway {
  const { api_key: key, name, headers = {}, secret_headers, zero_retention = false } = wanted;
  const no_training = wanted.no_training ?? true;
  const preset = presetOf(wanted.preset);
  if (world.gateways.some((each) => each.id !== gateway.id && each.name === name)) {
    throw new Refusal(409, "conflict", `There already is a gateway named "${name}".`);
  }
  const keeps_from_training = (preset.asked_each_time ?? false) || no_training;
  Object.assign(gateway, { name, headers, zero_retention, no_training, keeps_from_training, preset: preset.key, base_url: addressOf(wanted, preset) });
  gateway.sign_in = signInOf(gateway.sign_in, wanted, now);
  gateway.key_hint = gateway.sign_in.method === "key" ? (key?.slice(-4) ?? gateway.key_hint ?? "") : "";
  if (secret_headers) gateway.secret_headers = Object.keys(secret_headers);
  Object.assign(gateway, outcomeOf(gateway, wanted), { refreshed_at: now });
  if (gateway.status === "error" && gateway.sign_in.renews) {
    Object.assign(gateway.sign_in, { renewal_works: false, valid_minutes: null, detail: gateway.status_detail });
  }
  if (!gateway.is_demo && gateway.preset !== "openrouter") {
    gateway.data_policy = no_training
      ? "You stated that this gateway does not train on your data. Dobby cannot enforce it."
      : "This gateway may train on your data.";
  }
  const listed = world.models.some((each) => each.gateway_id === gateway.id);
  if (gateway.status === "ok" && !listed && preset.lists_models) {
    const offered = gateway.is_demo ? [demoModel] : models.slice(0, 6);
    for (const each of offered) world.models.push(offeredBy(gateway, each));
  }
  gateway.model_count = world.models.filter((each) => each.gateway_id === gateway.id).length;
  gateway.tested = gateway.status === "ok" ? testedOf(gateway) : "";
  return gateway;
}

const offeredBy = (gateway: Gateway, model: ModelInfo): ModelInfo => ({
  ...structuredClone(model),
  ref: `${gateway.id}/${model.model_id}`,
  gateway_id: gateway.id,
  gateway_name: gateway.name,
});

export function addGateway(world: World, wanted: GatewayWrite, id: string, now: string): Gateway {
  const is_demo = wanted.preset === "demo";
  const gateway: Gateway = {
    id,
    name: wanted.name,
    preset: "custom",
    base_url: "",
    key_hint: "",
    headers: {},
    data_policy: is_demo ? "Nothing leaves this computer." : "",
    no_training: true,
    keeps_from_training: true,
    secret_headers: [],
    tested: "",
    sign_in: signIn({ method: "none" }),
    zero_retention: false,
    status: "ok",
    status_detail: "",
    model_count: 0,
    refreshed_at: now,
    is_demo,
  };
  tryGateway(world, gateway, wanted, now); // one that is refused is not stored
  world.gateways.push(gateway);
  return gateway;
}

/** A model that is there, or one that a person has just named. */
export function namedModel(world: World, ref: string): ModelInfo {
  const known = world.models.find((each) => each.ref === ref);
  if (known) return known;
  const gateway = world.gateways.find((each) => ref.startsWith(`${each.id}/`));
  if (!gateway) throw new Refusal(404, "not_found", `There is no model "${ref}".`);
  const model_id = ref.slice(gateway.id.length + 1);
  const unknown = { value: null, provenance: "unknown", said: null, said_by: "unknown", note: "" } as const;
  const model: ModelInfo = {
    ...offeredBy(gateway, { ...models[0]!, model_id, name: model_id }),
    tools: { ...unknown },
    structured_output: { ...unknown },
    vision: { ...unknown },
    reasoning: { ...unknown },
    parallel_tools: { ...unknown },
    probed_at: null,
  };
  world.models.push(model);
  gateway.model_count = (gateway.model_count ?? 0) + 1;
  return model;
}

/** A name with "missing" in it is one that the gateway does not have. */
export function tryModel(model: ModelInfo, now: string): ModelInfo {
  if (model.model_id.includes("missing")) {
    const why = `${model.gateway_name} has no deployment named “${model.model_id}”. There a model's name is the one you gave its deployment.`;
    return Object.assign(model, { probed_at: now, probe_notes: [`The test ended early. ${why}`] });
  }
  for (const field of ["tools", "structured_output", "vision", "parallel_tools"] as const) {
    model[field] = { ...model[field], value: model[field].value ?? field !== "vision", provenance: "probe" };
  }
  return Object.assign(model, { probed_at: now, probe_notes: ["It calls one tool at a time."] });
}
