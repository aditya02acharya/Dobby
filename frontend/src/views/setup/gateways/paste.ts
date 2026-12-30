import type { GatewayPreset } from "@/api/contract";
import { hostOf } from "@/lib/sites";

// Takes apart what people paste: a key, an address, both, lines of an .env file, or a key file.
// Whose key it is, is for the server to say (`POST /gateways/recognise`). Here it is only sorted.

/** What signs in, by the names the server gives the parts. */
export interface Entered {
  api_key: string;
  access_key_id: string;
  secret_access_key: string;
  session_token: string;
  region: string;
  service_account: string;
  cloud: string;
  tenant_id: string;
  client_id: string;
  client_secret: string;
  certificate: string;
  scope: string;
  token_url: string;
  audience: string;
  secret_ends_on: string;
}

export interface Pasted {
  /** The one piece by which the server can tell what this is. Empty when there is only an address. */
  clue: string;
  address: string;
  /** The service that the name before the key speaks of, as in MISTRAL_API_KEY=…, and that name. */
  named: { preset: string; by: string } | null;
  entered: Partial<Entered>;
}

const ADDRESS = /^(https?:\/\/\S+|(localhost|\d+(\.\d+){3}|[\w-]+(\.[\w-]+)*\.[a-z]{2,10})(:\d+)?(\/\S*)?)$/;
const AWS_ID = /^A[KS]IA[A-Z0-9]{12,}$/;
// A colon needs a space after it, or it belongs to an address. Keys may end in "=".
const LINE = /^(?:export\s+|set\s+|\$env:)?([A-Za-z_]\w*)\s*(?:=|:\s)\s*["']?([^"'=\s][^"'\s]*)["']?[;,]?$/;

const FIELDS: readonly [RegExp, keyof Entered][] = [
  [/access_key_id$/, "access_key_id"],
  [/secret_access_key$/, "secret_access_key"],
  [/session_token$/, "session_token"],
  [/region$/, "region"],
  [/tenant_id$/, "tenant_id"],
  [/client_id$/, "client_id"],
  [/client_secret$/, "client_secret"],
  [/scope$/, "scope"],
  [/token_url$/, "token_url"],
  [/audience$/, "audience"],
];

/** Services whose keys have no form of their own are known by the names people give the variables. */
const NAMES = ["azure", "openrouter", "anthropic", "openai", "gemini", "mistral", "deepseek", "xai", "cerebras", "fireworks", "groq", "together", "litellm"];

export function isAddress(text: string): boolean {
  return ADDRESS.test(text.trim());
}

export function takeApart(text: string): Pasted {
  const whole = text.trim();
  const nothing = { address: "", named: null };
  if (whole.startsWith("{")) return { ...nothing, clue: whole, entered: { service_account: whole } };
  if (whole.includes("-----BEGIN ")) return { ...nothing, clue: whole, entered: { certificate: whole } };
  const lines = whole.split("\n").map((line) => LINE.exec(line.trim()));
  const pairs = lines.flatMap((match) => (match ? [[match[1]!, match[2]!] as const] : []));
  return pairs.length > 0 ? fromLines(pairs) : fromPieces(whole);
}

function fromLines(pairs: readonly (readonly [string, string])[]): Pasted {
  const entered: Partial<Entered> = {};
  let address = "";
  let named: Pasted["named"] = null;
  for (const [by, value] of pairs) {
    const name = by.toLowerCase();
    const field = FIELDS.find(([ending]) => ending.test(name))?.[1];
    if (field) entered[field] = value;
    else if (isAddress(value)) address ||= value;
    else if (/key|token|secret/.test(name)) entered.api_key ??= value;
    const preset = NAMES.find((each) => name.split("_").includes(each));
    if (preset && !field) named ??= { preset, by };
  }
  return { clue: entered.access_key_id ?? entered.api_key ?? entered.client_secret ?? "", address, named, entered };
}

function fromPieces(whole: string): Pasted {
  const pieces = whole.split(/[\s,]+/).filter(Boolean);
  const address = pieces.find(isAddress) ?? "";
  const rest = pieces.filter((piece) => piece !== address);
  const id = rest.find((piece) => AWS_ID.test(piece));
  if (id) {
    const [secret_access_key = "", session_token = ""] = rest.filter((piece) => piece !== id);
    return { clue: id, address, named: null, entered: { access_key_id: id, secret_access_key, session_token } };
  }
  const [only = ""] = rest;
  // Several words are no key. The server says so, and nothing is filled in.
  return { clue: rest.join(" "), address, named: null, entered: rest.length === 1 ? { api_key: only } : {} };
}

const CLOUDS: readonly [RegExp, string][] = [
  [/\.(openai|services\.ai|cognitiveservices)\.azure\.(com|us|cn)$/, "azure"],
  [/^bedrock-mantle\./, "bedrock"],
  [/^bedrock-runtime/, "bedrock-runtime"],
  [/aiplatform\..*googleapis\.com$/, "vertex"],
];
const HERE = /^(localhost|127\.0\.0\.1|host\.docker\.internal)(?=:)/;

/** The names that a computer has for itself, inside a container and outside, are one. */
const samely = (host: string) => host.replace(HERE, "here");

/** The service an address belongs to, or null for one that Dobby does not know. */
export function presetAt(address: string, presets: readonly GatewayPreset[]): string | null {
  const host = hostOf(address);
  if (host === "") return null;
  const cloud = CLOUDS.find(([pattern]) => pattern.test(host.replace(/:\d+$/, "")))?.[1];
  if (cloud) return cloud;
  return presets.find((each) => each.base_url !== "" && !each.base_url.includes("{") && samely(hostOf(each.base_url)) === samely(host))?.key ?? null;
}
