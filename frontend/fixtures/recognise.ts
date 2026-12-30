import type { SecretGuess, SignInMethod } from "../src/api/contract.ts";

// The forms that the tests and pictures use, in the server's words. The whole list, and what is
// known about each, is in backend/dobby/gateway/recognise.py.

type Shape = [RegExp, string, string | null, SignInMethod | null, string[]?, string?];

const SHAPES: Shape[] = [
  [
    /^sk-ant-admin/,
    "an Anthropic admin key",
    "anthropic",
    "key",
    ["api_key"],
    "An admin key manages an organisation and cannot call models. Create an ordinary API key in the Claude Console.",
  ],
  [/^sk-ant-/, "an Anthropic API key", "anthropic", "key"],
  [/^sk-or-/, "an OpenRouter API key", "openrouter", "key"],
  [/^sk-proj-/, "an OpenAI API key", "openai", "key"],
  [/^AIza/, "a Google API key", "gemini", "key", [], "Keys for other Google services, such as Maps, look the same. It has to be one from Google AI Studio."],
  [/^ABSK/, "an Amazon Bedrock API key", "bedrock", "key", ["region"]],
  [/^AKIA/, "an AWS access key id", "bedrock", "aws", ["region", "secret_access_key"], "This is the first of two parts. The secret access key belongs to it."],
  [/^\S{3}\dQ~/, "a client secret of Microsoft Entra ID", null, "entra", ["base_url", "tenant_id", "client_id", "scope"]],
];

export function recognise(text: string): SecretGuess {
  const nothing = { preset: null, method: null, needs: [], found: {}, warning: "" };
  if (text.startsWith("{") && text.includes('"service_account"')) {
    const { project_id: project = "", client_email: account = "" } = JSON.parse(text) as Record<string, string>;
    const kind = "the key of a Google Cloud service account";
    return { ...nothing, preset: "vertex", method: "google", kind, found: { project, account }, message: `This looks like ${kind}.` };
  }
  const shape = SHAPES.find(([pattern]) => pattern.test(text));
  if (!shape) return { ...nothing, kind: "unknown", message: "Not sure whose this is. Choose the service it belongs to." };
  const [, kind, preset, method, needs = [], warning = ""] = shape;
  return { preset, method, kind, needs, found: {}, message: `This looks like ${kind}.`, warning };
}
