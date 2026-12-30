import type { Gateway, GatewayPreset, GatewayWrite, SecretGuess, SignInMethod } from "@/api/contract";
import { needsPromise } from "@/lib/models";
import { hostOf } from "@/lib/sites";
import { readHeaders, writeHeaders } from "./address";
import type { Entered, Pasted } from "./paste";
import { presetAt } from "./paste";

/** A gateway as it is being entered. Secrets are in it only until the server has stored them. */
export interface Draft {
  preset: string | null;
  method: SignInMethod;
  /** Null follows the service. */
  name: string | null;
  /** Null is the service's own address. */
  address: string | null;
  /** The parts that a service's own address leaves open, such as a region. */
  place: Readonly<Record<string, string>>;
  entered: Entered;
  headers: string;
  secretHeaders: readonly SecretHeader[];
  /** Null until a person has said it. */
  noTraining: boolean | null;
  zeroRetention: boolean;
}

export interface SecretHeader {
  name: string;
  value: string;
  /** The server has a value, which it does not show. */
  stored: boolean;
}

const NOTHING: Entered = {
  api_key: "",
  access_key_id: "",
  secret_access_key: "",
  session_token: "",
  region: "",
  service_account: "",
  cloud: "public",
  tenant_id: "",
  client_id: "",
  client_secret: "",
  certificate: "",
  scope: "",
  token_url: "",
  audience: "",
  secret_ends_on: "",
};

export const emptyDraft: Draft = {
  preset: null,
  method: "key",
  name: null,
  address: null,
  place: {},
  entered: NOTHING,
  headers: "",
  secretHeaders: [],
  noTraining: null,
  zeroRetention: false,
};

export const named = (presets: readonly GatewayPreset[], key: string | null) => presets.find((each) => each.key === key);

/** One that is stored, to change. Its secrets stay where they are. */
export function draftOf(gateway: Gateway, presets: readonly GatewayPreset[]): Draft {
  const { sign_in: signIn } = gateway;
  return {
    preset: gateway.preset,
    method: signIn.method,
    name: gateway.name,
    address: gateway.base_url === named(presets, gateway.preset)?.base_url ? null : gateway.base_url,
    place: {},
    entered: {
      ...NOTHING,
      access_key_id: signIn.access_key_id ?? "",
      region: signIn.region ?? "",
      cloud: signIn.cloud ?? "public",
      tenant_id: signIn.tenant_id ?? "",
      client_id: signIn.client_id ?? "",
      scope: signIn.scope ?? "",
      token_url: signIn.token_url ?? "",
      audience: signIn.audience ?? "",
      secret_ends_on: signIn.secret_ends_on ?? "",
    },
    headers: writeHeaders(gateway.headers ?? {}),
    secretHeaders: (gateway.secret_headers ?? []).map((name) => ({ name, value: "", stored: true })),
    noTraining: gateway.no_training ?? null,
    zeroRetention: gateway.zero_retention ?? false,
  };
}

/** What a person wrote stays. What belonged to the last service goes with it. */
export function choose(draft: Draft, key: string, presets: readonly GatewayPreset[]): Draft {
  if (key === draft.preset) return draft;
  const [from, to] = [named(presets, draft.preset), named(presets, key)];
  if (!to) return draft;
  const ways = to.sign_ins ?? [];
  const mayBeNone = !to.needs_key && ways.includes("none");
  // A server of one's own asks for nothing, unless something was pasted for it.
  const open = to.on_own_machine && draft.method === "key" && draft.entered.api_key === "";
  const fits = ways.includes(draft.method) && (draft.method !== "none" || mayBeNone);
  const itsOwn = draft.address !== null && from !== undefined && from.key !== "custom" && presetAt(draft.address, presets) === from.key;
  return {
    ...draft,
    preset: key,
    method: open && mayBeNone ? "none" : fits ? draft.method : (ways[0] ?? "key"),
    address: itsOwn ? null : draft.address,
    noTraining: null,
  };
}

/** Fills in what was pasted. Whatever is still missing is then asked for. */
export function fill(draft: Draft, pasted: Pasted, guess: SecretGuess | null, presets: readonly GatewayPreset[]): Draft {
  const entered = { ...pasted.entered };
  // The server names the very thing as missing when what was pasted cannot be used.
  for (const field of ["api_key", "service_account"] as const) if (guess?.needs?.includes(field)) delete entered[field];
  const at = pasted.address === "" ? null : (presetAt(pasted.address, presets) ?? "custom");
  const key = at ?? guess?.preset ?? pasted.named?.preset ?? null;
  const next: Draft = {
    ...draft,
    preset: null,
    method: guess?.method ?? "key",
    address: pasted.address || null,
    place: {
      ...(guess?.found?.["project"] && { project: guess.found["project"] }),
      ...(entered.region && { region: entered.region }),
    },
    entered: { ...NOTHING, ...entered },
    noTraining: null,
  };
  return key === null ? next : choose(next, key, presets);
}

/** A service's own address with what was filled in, as far as it was. */
export function addressOf(draft: Draft, preset: GatewayPreset): string {
  if (draft.address !== null) return draft.address.trim();
  return preset.base_url.replaceAll(/\{(\w+)\}/g, (blank, name: string) => placeOf(draft, preset, name).trim() || blank);
}

export function placeOf(draft: Draft, preset: GatewayPreset, name: string): string {
  return draft.place[name] ?? preset.fields?.find((each) => each.name === name)?.default ?? "";
}

/** Whether the address has to be written, because nobody can know it. One on somebody's own machine may differ. */
export function asksForAddress(draft: Draft, preset: GatewayPreset): boolean {
  return draft.address !== null || !preset.base_url.startsWith("https:");
}

/** An address of AWS says its region. Another one, such as a proxy's, does not. */
export function asksForRegion(draft: Draft, preset: GatewayPreset): boolean {
  return draft.method === "aws" && !/^bedrock-(mantle|runtime(-fips)?)\./.test(hostOf(addressOf(draft, preset)));
}

/** The server to which a stored secret may go. Without encryption it counts as another one. */
const serverOf = (address: string) => `${/^http:/i.test(address) ? "http" : "https"}://${hostOf(address)}`;

const isSameServer = (draft: Draft, preset: GatewayPreset, stored: Gateway) =>
  serverOf(addressOf(draft, preset)) === serverOf(stored.base_url);

/** The stored secret goes with the same way to sign in, at the same server, as the same caller. Otherwise it is asked for again. */
export function isKept(draft: Draft, preset: GatewayPreset, stored: Gateway | undefined): boolean {
  if (!stored || stored.sign_in.method !== draft.method) return false;
  if (!isSameServer(draft, preset, stored)) return false;
  const { entered } = draft;
  switch (draft.method) {
    case "aws":
      return entered.access_key_id.trim() === stored.sign_in.access_key_id && (!asksForRegion(draft, preset) || entered.region.trim() === stored.sign_in.region);
    case "entra":
      return entered.cloud === (stored.sign_in.cloud ?? "public");
    case "oauth":
      return entered.token_url.trim() === stored.sign_in.token_url;
    default:
      return true;
  }
}

export type Problems = Partial<Record<keyof Entered | "address" | "headers" | "secretHeaders" | "noTraining" | `place.${string}`, string>>;

/** What has to be filled in or corrected before the server is asked. */
export function problemsOf(draft: Draft, preset: GatewayPreset, stored: Gateway | undefined): Problems {
  const problems: Problems = {};
  const { entered } = draft;
  const missing = (field: keyof Entered, words: string) => {
    if (entered[field].trim() === "") problems[field] = words;
  };
  const address = addressOf(draft, preset);
  if (asksForAddress(draft, preset) && hostOf(address) === "") {
    problems.address = `Paste the address, such as ${preset.address_example || "https://models.example.com/v1"}.`;
  }
  if (draft.address === null) {
    for (const { name, label, example, required } of preset.fields ?? []) {
      const words = placeOf(draft, preset, name).trim();
      if (required && words === "") problems[`place.${name}`] = `Enter the ${midSentence(label)}, such as ${example}.`;
    }
  }
  const kept = isKept(draft, preset, stored);
  const isStored = stored?.sign_in.method === draft.method;
  const secret = (field: keyof Entered, words: string) => {
    if (!kept) missing(field, isStored ? "Enter it again. A stored secret goes only to the server and the account it was entered for." : words);
  };
  switch (draft.method) {
    case "key":
      secret("api_key", !preset.needs_key && preset.sign_ins?.includes("none") ? "Paste the key, or choose that it asks for nothing." : `Paste the key that ${preset.name} gave you.`);
      break;
    case "aws":
      missing("access_key_id", "Paste the access key id. It begins with AKIA or ASIA.");
      secret("secret_access_key", "Paste the secret access key. AWS showed it once, when the key was made.");
      if (entered.access_key_id.trim().startsWith("ASIA")) secret("session_token", "A key id that begins with ASIA needs its session token.");
      if (asksForRegion(draft, preset)) missing("region", "Enter the AWS region, such as us-east-1.");
      break;
    case "google":
      secret("service_account", "Choose the JSON file of the service account, or paste its text.");
      break;
    case "entra":
      missing("tenant_id", "Enter the tenant id: the directory (tenant) id, or its domain name.");
      missing("client_id", "Enter the application (client) id.");
      if (entered.certificate === "") secret("client_secret", "Paste the client secret, or use a certificate.");
      missing("scope", "Enter the scope, such as api://<application id of the gateway>/.default.");
      break;
    case "oauth":
      missing("token_url", "Paste the address that gives the tokens, such as https://login.example.com/oauth2/token.");
      missing("client_id", "Enter the client id.");
      secret("client_secret", "Paste the client secret.");
      break;
    default:
  }
  const headers = readHeaders(draft.headers);
  if ("problem" in headers) problems.headers = headers.problem;
  const headersKept = stored !== undefined && isSameServer(draft, preset, stored);
  if (draft.secretHeaders.some(({ name, value, stored: has }) => name.trim() === "" || (value === "" && !(has && headersKept)))) {
    problems.secretHeaders = "Every secret header needs a name and a value.";
  }
  if (needsPromise(preset) && draft.noTraining === null) problems.noTraining = "Say what this service does with your data.";
  return problems;
}

const midSentence = (label: string) => (/^[A-Z]{2}/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1));

/** The draft as the server takes it. Null stands for a secret that it has already. */
export function writeOf(draft: Draft, preset: GatewayPreset, name: string): GatewayWrite {
  const { entered, method } = draft;
  const trimmed = Object.fromEntries(Object.entries(entered).map(([field, value]) => [field, value.trim()])) as unknown as Entered;
  const secret = (field: keyof Entered) => trimmed[field] || null;
  const headers = readHeaders(draft.headers);
  return {
    name,
    preset: preset.key,
    base_url: draft.address === null && (preset.fields ?? []).length > 0 ? "" : addressOf(draft, preset),
    place: draft.address === null ? Object.fromEntries((preset.fields ?? []).map((each) => [each.name, placeOf(draft, preset, each.name).trim()])) : {},
    api_key: method === "key" ? secret("api_key") : null,
    sign_in: { method, ...partsOf(method, trimmed, secret) },
    headers: "headers" in headers ? headers.headers : {},
    secret_headers: Object.fromEntries(draft.secretHeaders.map((each) => [each.name.trim(), each.value.trim() || null])),
    no_training: draft.noTraining ?? !needsPromise(preset),
    zero_retention: draft.zeroRetention,
  };
}

function partsOf(method: SignInMethod, entered: Entered, secret: (field: keyof Entered) => string | null): Partial<NonNullable<GatewayWrite["sign_in"]>> {
  const { access_key_id, region, tenant_id, client_id, scope, token_url, audience } = entered;
  switch (method) {
    case "aws":
      return { access_key_id, region, secret_access_key: secret("secret_access_key"), session_token: secret("session_token") };
    case "google":
      return { service_account: secret("service_account") };
    case "entra":
      return {
        cloud: entered.cloud as "public",
        tenant_id,
        client_id,
        scope,
        client_secret: entered.certificate ? null : secret("client_secret"),
        certificate: secret("certificate"),
        secret_ends_on: secret("secret_ends_on"),
      };
    case "oauth":
      return { token_url, client_id, scope, audience, client_secret: secret("client_secret"), secret_ends_on: secret("secret_ends_on") };
    default:
      return {};
  }
}

/** A name that no other gateway has: "Anthropic", then "Anthropic 2". */
export function nameOf(draft: Draft, preset: GatewayPreset, taken: readonly string[]): string {
  const given = draft.name?.trim();
  if (given) return given;
  const usual = preset.key === "custom" ? hostOf(addressOf(draft, preset)) || preset.name : preset.name;
  const used = new Set(taken);
  let name = usual;
  for (let n = 2; used.has(name); n += 1) name = `${usual} ${n}`;
  return name;
}

const LOGINS: Record<string, string> = {
  public: "login.microsoftonline.com",
  us_government: "login.microsoftonline.us",
  china: "login.partner.microsoftonline.cn",
};

/** Where the secret goes, said before anything is sent. */
export function journeyOf(draft: Draft, preset: GatewayPreset): string {
  const address = addressOf(draft, preset);
  const host = (address.includes("{") ? "" : hostOf(address)) || (preset.key === "custom" ? "the gateway" : preset.name);
  switch (draft.method) {
    case "none":
      return `Dobby asks ${host} for its models.`;
    case "key":
      return `The key goes to ${host}, and nowhere else.`;
    case "aws":
      return `Requests to ${host} are signed with the key. The key itself is not sent.`;
    case "google":
      return `Google gives Dobby a token for this file, and the token goes to ${host}. The private key is not sent.`;
    case "entra": {
      const login = LOGINS[draft.entered.cloud];
      const kept = draft.entered.certificate ? "The private key is not sent." : `The secret goes only to ${login}.`;
      return `Dobby gets a token from ${login} and sends that to ${host}. ${kept}`;
    }
    case "oauth": {
      const login = hostOf(draft.entered.token_url) || "the token server";
      return `Dobby gets a token from ${login} and sends that to ${host}. The secret goes only to ${login}.`;
    }
  }
}
