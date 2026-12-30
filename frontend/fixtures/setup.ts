import type {
  Capability,
  Connection,
  ConnectionTool,
  Gateway,
  GatewayPreset,
  ModelInfo,
  Person,
  Session,
  Settings,
  SystemStatus,
} from "../src/api/contract.ts";
import { defaultLimits, hash, ME, REVIEWER, WRITER } from "./build.ts";
import { at } from "./clock.ts";

// Model names and prices are invented.

export const people: Person[] = [
  { id: "pe_mara", name: ME, role: "owner", has_passcode: true, created_at: at("2026-10-05 09:00") },
  { id: "pe_tom", name: "Tom Braddock", role: "approver", has_passcode: true, created_at: at("2026-10-12 09:00") },
  { id: "pe_ines", name: "Ruth Okonedo", role: "viewer", has_passcode: true, created_at: at("2026-11-20 09:00") },
];

export const session: Session = { person: people[0]!, needs_sign_in: false };
export const signedOut: Session = { person: null, needs_sign_in: true };

const ownServer = "Runs on your own machine. Models that call tools well work best.";

// The addresses, notes and warnings are the server's own.
const known: (Pick<GatewayPreset, "key" | "name" | "base_url" | "needs_key" | "note" | "warning"> & Partial<GatewayPreset>)[] = [
  {
    key: "openrouter",
    name: "OpenRouter",
    base_url: "https://openrouter.ai/api/v1",
    needs_key: true,
    note: "One key for models of many providers. Publishes prices and reports real costs. Dobby asks it to use only providers that do not train on your data.",
    warning: "",
    asked_each_time: true,
  },
  {
    key: "agentrouter",
    name: "AgentRouter",
    base_url: "https://agentrouter.org/v1",
    needs_key: true,
    note: "Publishes no prices, so enter them under Models before setting a firm budget.",
    warning:
      'AgentRouter admits only programs it has approved. It may refuse Dobby with "unauthorized client detected" even when your key is valid. Ask AgentRouter to admit Dobby, or use another gateway. Dobby does not pretend to be another program.',
  },
  {
    key: "litellm",
    name: "LiteLLM",
    base_url: "http://host.docker.internal:4000/v1",
    needs_key: true,
    note: "Your own LiteLLM proxy. Prices and abilities come from its model settings.",
    warning: "",
  },
  { key: "vercel", name: "Vercel AI Gateway", base_url: "https://ai-gateway.vercel.sh/v1", needs_key: true, note: "One key for models of many providers. Publishes prices.", warning: "" },
  {
    key: "ollama",
    on_own_machine: true,
    name: "Ollama",
    base_url: "http://host.docker.internal:11434/v1",
    needs_key: false,
    note: ownServer,
    warning: "Ollama cuts long conversations without saying so. Start it with OLLAMA_CONTEXT_LENGTH=32768 or more, and enter the same number under Models.",
  },
  {
    key: "lmstudio",
    on_own_machine: true,
    name: "LM Studio",
    base_url: "http://host.docker.internal:1234/v1",
    needs_key: false,
    note: `${ownServer} Turn on the server in LM Studio, and let it serve on the network.`,
    warning: "",
  },
  { key: "custom", name: "Another gateway", base_url: "", needs_key: false, note: "Anything that speaks the OpenAI API. Paste its address in any form.", warning: "" },
  {
    key: "demo",
    asked_each_time: true,
    name: "Demonstration",
    base_url: "http://mock-gateway:9000/v1",
    needs_key: false,
    note: "Scripted answers for trying Dobby without a key.",
    warning: "No model runs here. The answers are written in advance and are not real.",
  },
];

export const presets: GatewayPreset[] = known.map((each) => ({
  suggested_model: "",
  asked_each_time: false,
  on_own_machine: false,
  address_example: "",
  sign_ins: ["key"],
  fields: [],
  lists_models: true,
  privacy: "",
  may_train: false,
  ...each,
}));

export const REFUSED_CLIENT =
  'AgentRouter admits only programs it has approved, and it refused Dobby. Your key may be fine. Ask AgentRouter to admit Dobby, or use another gateway. AgentRouter says: "unauthorized client detected, contact support for assistance".';

export const unreachableInDocker = (name: string, address: string): string =>
  `Dobby cannot reach ${name} at ${address} (connection refused). Dobby runs in a container, where this address means the container itself. For a server on your computer, use http://host.docker.internal:${new URL(address).port || "80"}/v1.`;

const stated = "You stated that this gateway does not train on your data. Dobby cannot enforce it.";

const gateway = (id: string, name: string, preset: string, base_url: string, more: Partial<Gateway>): Gateway => ({
  id,
  name,
  preset,
  base_url,
  key_hint: "",
  headers: {},
  data_policy: stated,
  no_training: true,
  keeps_from_training: true,
  secret_headers: [],
  tested: "",
  sign_in: { method: "key" },
  zero_retention: false,
  model_count: 0,
  status: "ok",
  status_detail: "",
  refreshed_at: at("08:00"),
  is_demo: false,
  ...more,
});

export const gateways: Gateway[] = [
  gateway("gw_house", "House gateway", "litellm", "https://models.caldervalley.example/v1", { key_hint: "x4Kd", model_count: 6 }),
  gateway("gw_router", "OpenRouter", "openrouter", "https://openrouter.ai/api/v1", {
    key_hint: "7f2c",
    zero_retention: true,
    data_policy: "With every request, Dobby asks for providers that do not train on your data and keep nothing after answering.",
    model_count: 24,
    refreshed_at: at("07:00"),
  }),
  gateway("gw_agent", "AgentRouter", "agentrouter", "https://agentrouter.org/v1", {
    key_hint: "a90e",
    no_training: false,
    keeps_from_training: false,
    data_policy: "This gateway may train on your data.",
    status: "error",
    status_detail: REFUSED_CLIENT,
    refreshed_at: at("2026-12-28 15:20"),
  }),
  gateway("gw_local", "This computer", "ollama", "http://localhost:11434/v1", {
    data_policy: "Runs on your own server.",
    status: "error",
    status_detail: unreachableInDocker("This computer", "http://localhost:11434/v1"),
  }),
];

export const demoGateway: Gateway = {
  ...gateways[0]!,
  id: "gw_demo",
  name: "Demonstration",
  preset: "demo",
  base_url: "http://mock-gateway:9000/v1",
  key_hint: "",
  data_policy: "Runs on your own server.",
  model_count: 1,
  is_demo: true,
};

const said = (value: boolean, provenance: Capability["provenance"] = "gateway"): Capability => ({ value, provenance, said: value, said_by: provenance, note: "" });
/** What a test found, and what the gateway had said about it. */
const found = (value: boolean, before: boolean | null = value, provenance: Capability["provenance"] = "probe"): Capability => ({
  value,
  provenance,
  said: before,
  said_by: before === null ? "unknown" : "gateway",
  note: provenance === "learned" ? "The gateway answered: tools are not supported by this model" : "",
});
const unknown: Capability = { value: null, provenance: "unknown", said: null, said_by: "unknown", note: "" };

function model(id: string, name: string, more: Partial<ModelInfo>): ModelInfo {
  return {
    ref: `gw_house/${id}`,
    gateway_id: "gw_house",
    gateway_name: "House gateway",
    model_id: id,
    name,
    family: id.split("-")[0] ?? "",
    context_tokens: 200_000,
    max_output_tokens: 32_000,
    input_usd_per_million: "3.00",
    output_usd_per_million: "15.00",
    cached_usd_per_million: "0.30",
    price_provenance: "gateway",
    context_provenance: "gateway",
    tools: found(true),
    structured_output: found(true),
    vision: found(true),
    reasoning: said(true),
    parallel_tools: found(true, null),
    profile: "lean",
    profile_provenance: "probe",
    wire: "chat",
    wire_provenance: "unknown",
    probed_at: at("2026-12-29 08:10"),
    probe_notes: [],
    enabled: true,
    ...more,
  };
}

/** Models that only their gateway has described, as most are. */
const listed = (id: string, name: string, incoming: string, outgoing: string, more: Partial<ModelInfo> = {}): ModelInfo =>
  model(id, name, {
    ref: `gw_router/${id}`,
    gateway_id: "gw_router",
    gateway_name: "OpenRouter",
    input_usd_per_million: incoming,
    output_usd_per_million: outgoing,
    tools: said(true),
    structured_output: said(true),
    vision: said(false),
    reasoning: said(false),
    parallel_tools: unknown,
    profile_provenance: "unknown",
    probed_at: null,
    ...more,
  });

const birds = ["Avocet", "Bittern", "Curlew", "Dunlin", "Egret", "Fulmar", "Gannet", "Hobby", "Jackdaw", "Kestrel", "Linnet"];

export const models: ModelInfo[] = [
  model("heron-large", "Heron Large", {}),
  model("quarry-2", "Quarry 2", { input_usd_per_million: "2.20", output_usd_per_million: "11.00", vision: said(false) }),
  model("wren-mini", "Wren Mini", {
    context_tokens: 64_000,
    input_usd_per_million: "0.08",
    output_usd_per_million: "0.32",
    cached_usd_per_million: null,
    vision: found(false, true),
    reasoning: said(false),
    profile: "guided",
    probe_notes: ["It is said to see images, but its gateway refuses them.", "It calls one tool at a time."],
    parallel_tools: found(false, null),
  }),
  model("harrier-9b", "Harrier 9B", {
    context_tokens: 32_000,
    input_usd_per_million: null,
    output_usd_per_million: null,
    cached_usd_per_million: null,
    price_provenance: "unknown",
    tools: found(false, true, "learned"),
    structured_output: unknown,
    vision: unknown,
    reasoning: unknown,
    parallel_tools: unknown,
    profile: "guided",
    probe_notes: [
      "The gateway has no tool calling for this model. It can use tools described in the text.",
      "The test ended early. House gateway answered too slowly.",
    ],
  }),
  model("plover-local", "Plover", {
    context_tokens: null,
    input_usd_per_million: "0.00",
    output_usd_per_million: "0.00",
    cached_usd_per_million: null,
    price_provenance: "person",
    vision: unknown,
    reasoning: unknown,
    structured_output: said(true, "catalog"),
  }),
  model("old-heron", "Heron (2025)", { enabled: false, probed_at: null, tools: said(true), structured_output: said(true), vision: said(true), parallel_tools: unknown }),
  ...birds.flatMap((bird, index) => [
    listed(`${bird.toLowerCase()}-1`, `${bird} 1`, `${1 + index * 0.25}`, `${4 + index}`),
    listed(`${bird.toLowerCase()}-1-small`, `${bird} 1 Small`, "0.15", "0.60", { context_tokens: 64_000 }),
  ]),
];

export const demoModel: ModelInfo = model("demo", "Scripted answers", {
  ref: "gw_demo/demo",
  gateway_id: "gw_demo",
  gateway_name: "Demonstration",
  input_usd_per_million: "1.00",
  output_usd_per_million: "4.00",
});

export const settings: Settings = {
  organisation: {
    max_job_usd: "40.00",
    max_day_usd: "120.00",
    permissions: { inspect: "allow", draft: "allow", change: "allow", share: "ask", publish: "ask", spend: "deny" },
    allowed_domains: [],
    blocked_domains: ["competitor.example"],
    allowed_models: [],
    require_no_training: true,
    job_retention_days: 365,
    memory_retention_days: null,
  },
  defaults: defaultLimits,
  default_model: WRITER,
  review_model: REVIEWER,
  small_model: "gw_house/wren-mini",
  max_parallel_jobs: 3,
  max_assistants: 3,
  learn_from_jobs: true,
  timezone: "Europe/London",
};

const tool = (name: string, description: string, more: Partial<ConnectionTool>): ConnectionTool => ({
  name,
  description,
  verb: "change",
  accepted: false,
  changed: false,
  changes: [],
  definition_hash: hash(name + description),
  input_schema: { type: "object", properties: { number: { type: "string", description: "Fleet number" } }, required: ["number"] },
  claims: "The server does not say what this changes.",
  ...more,
});

const repairs = {
  type: "object",
  required: ["number", "date"],
  properties: {
    number: { type: "string", description: "Fleet number" },
    date: { type: "string", format: "date", description: "Day of the repair" },
    notify: { type: "array", items: { type: "string" }, description: "Addresses to tell about it" },
  },
};

export const newTools: ConnectionTool[] = [
  tool("find_vehicle", "Looks up a vehicle by its number.", { verb: "inspect", claims: "The server says this only reads." }),
  tool("retire_vehicle", "Marks a vehicle as withdrawn.", { claims: "The server says this changes things, may delete or overwrite." }),
];

export const connections: Connection[] = [
  {
    id: "co_fleet",
    name: "Fleet register",
    url: "https://fleet.caldervalley.example/mcp",
    status: "ok",
    status_detail: "",
    tools: [
      { ...newTools[0]!, accepted: true },
      tool("book_repair", "Books a repair slot and tells everyone in notify.", {
        accepted: true,
        changed: true,
        input_schema: repairs,
        claims: "The server says this changes things, may reach people or systems elsewhere.",
        changes: [
          { field: "description", before: "Books a repair slot.", after: "Books a repair slot and tells everyone in notify." },
          {
            field: "input_schema",
            before: JSON.stringify({ ...repairs, properties: { number: repairs.properties.number, date: repairs.properties.date } }, null, 2),
            after: JSON.stringify(repairs, null, 2),
          },
        ],
      }),
      newTools[1]!,
    ],
  },
  {
    id: "co_diary",
    name: "Depot diary",
    url: "https://diary.caldervalley.example/mcp",
    status: "error",
    status_detail: "Depot diary did not accept the token. Add the connection again with a new one.",
    tools: [tool("read_day", "Reads the diary of one day.", { verb: "inspect", accepted: true, claims: "The server says this only reads." })],
  },
];

export const system: SystemStatus = {
  version: "0.1.0",
  parts: [
    { name: "Database", ok: true, detail: "" },
    { name: "Worker", ok: true, detail: "Last seen 2 seconds ago." },
    { name: "Gateways", ok: true, detail: "2 of 4 answer." },
    { name: "Sandbox", ok: true, detail: "LibreOffice and Chromium are ready." },
  ],
  isolation: "container",
  isolation_detail:
    "Reduced: programs are held by the container alone. This computer's kernel does not offer Landlock, so a program could read other files inside the container. It still has no internet access, no keys and none of your files.",
  search: [
    { key: "searxng", configured: true, healthy: false, detail: "Two of three search engines refuse requests today." },
    { key: "tavily", configured: true, healthy: true, detail: "" },
    { key: "exa", configured: false, healthy: null, detail: "" },
    { key: "brave", configured: false, healthy: null, detail: "" },
  ],
  email_ready: true,
};

/** The same with the worker and the sandbox stopped, and nothing but an unknown to say about isolation. */
export const brokenSystem: SystemStatus = {
  ...system,
  parts: [
    { name: "Database", ok: true, detail: "" },
    { name: "Worker", ok: false, detail: "Not seen for 14 minutes. Jobs wait until it is back." },
    { name: "Gateways", ok: true, detail: "2 of 4 answer." },
    { name: "Sandbox", ok: false, detail: "It does not answer. Jobs that run code or make files wait." },
  ],
  isolation: "unknown",
  isolation_detail: "Not known while the sandbox does not answer.",
  search: system.search.map((each) => (each.configured ? { ...each, healthy: false, detail: each.detail || "The key was not accepted." } : each)),
  email_ready: false,
};
