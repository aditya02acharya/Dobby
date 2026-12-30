import type { Gateway, GatewayWrite } from "../src/api/contract.ts";
import { demoModel, models, presets, REFUSED_CLIENT, unreachableInDocker } from "./setup.ts";
import type { World } from "./world.ts";

// Adding a gateway stores it, tries it, and lists its models. A key that contains "wrong" fails,
// and so do AgentRouter, which does not know Dobby, a server on localhost, which is the container
// itself, and Ollama, which nobody has started.

function outcomeOf({ api_key: key, base_url: address = "", name, preset }: GatewayWrite): Pick<Gateway, "status" | "status_detail"> {
  if (key?.includes("wrong")) return { status: "error", status_detail: "The gateway refused this key (401). Check that all of it was pasted." };
  if (address.includes("agentrouter.org")) return { status: "error", status_detail: REFUSED_CLIENT };
  if (/\/\/(localhost|127\.0\.0\.1)\b/.test(address)) return { status: "error", status_detail: unreachableInDocker(name, address) };
  if (preset === "ollama") return { status: "error", status_detail: "Nothing answered at this address. Start Ollama, then test it again." };
  return { status: "ok", status_detail: "" };
}

export function tryGateway(world: World, gateway: Gateway, wanted: GatewayWrite, now: string): Gateway {
  const { api_key: key, ...rest } = wanted;
  const asked = presets.find((each) => each.key === wanted.preset)?.asked_each_time ?? false;
  const keeps_from_training = asked || (wanted.no_training ?? true);
  Object.assign(gateway, rest, outcomeOf(wanted), { refreshed_at: now, keeps_from_training }, key ? { key_hint: key.slice(-4) } : {});
  if (!gateway.is_demo && gateway.preset !== "openrouter") {
    gateway.data_policy = wanted.no_training
      ? "You stated that this gateway does not train on your data. Dobby cannot enforce it."
      : "This gateway may train on your data.";
  }
  const listed = world.models.some((each) => each.gateway_id === gateway.id);
  if (gateway.status === "ok" && !listed) {
    const offered = gateway.is_demo ? [demoModel] : models;
    for (const each of offered) {
      world.models.push({ ...structuredClone(each), ref: `${gateway.id}/${each.model_id}`, gateway_id: gateway.id, gateway_name: gateway.name });
    }
  }
  gateway.model_count = world.models.filter((each) => each.gateway_id === gateway.id).length;
  return gateway;
}

export function addGateway(world: World, wanted: GatewayWrite, id: string, now: string): Gateway {
  const preset = presets.find((each) => each.key === wanted.preset);
  const gateway: Gateway = {
    id,
    name: wanted.name,
    preset: preset?.key ?? "custom",
    base_url: wanted.base_url ?? "",
    key_hint: "",
    headers: {},
    data_policy: preset?.key === "demo" ? "Nothing leaves this computer." : "",
    no_training: true,
    keeps_from_training: true,
    secret_headers: [],
    tested: "",
    sign_in: { method: "key" },
    zero_retention: false,
    status: "ok",
    status_detail: "",
    model_count: 0,
    refreshed_at: now,
    is_demo: preset?.key === "demo",
  };
  world.gateways.push(gateway);
  return tryGateway(world, gateway, wanted, now);
}
