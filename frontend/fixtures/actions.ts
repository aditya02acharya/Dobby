import type { Action } from "../src/api/contract.ts";
import { action, hash } from "./build.ts";

// Actions as the server prepares them: the preview is what will leave, word for word, and the
// changes hold both versions in full.

type Given = Partial<Omit<Action, "payload" | "preview" | "changes" | "replaces_id">> & { replaces?: Action };

export interface AttachedFile {
  deliverable_id: string;
  title: string;
  version: number;
  format: string;
  name: string;
  bytes: number;
}

export interface Letter extends Given {
  from: string;
  to: string[];
  cc?: string[];
  bcc?: string[];
  subject: string;
  body: string;
  attached?: AttachedFile[];
}

const line = (label: string, values: readonly string[]) => (values.length > 0 ? [`${label}: ${values.join(", ")}`] : []);
const files = (attached: readonly AttachedFile[]) =>
  attached.map(({ name, bytes }) => `${name} (${bytes.toLocaleString("en-GB")} bytes, ${hash(name).slice(0, 12)})`).join("\n");

export function letterAction(id: string, letter: Letter): Action {
  const { from, to, cc = [], bcc = [], subject, body, attached = [], ...more } = letter;
  const names = attached.map(({ name, version, title, bytes }) => `Attached: ${name} (version ${version} of “${title}”, ${bytes.toLocaleString("en-GB")} bytes)`);
  const head = [`From: ${from}`, ...line("To", to), ...line("Cc", cc), ...line("Hidden copy to", bcc), `Subject: ${subject}`, ...names];
  const attachments = attached.map(({ deliverable_id, title, version, format }) => ({ deliverable_id, title, version, format }));
  return finish(id, { destination: [...to, ...cc, ...bcc].join(", "), ...more }, {
    tool: "email",
    verb: "share",
    payload: { from, to, cc, bcc, subject, body, attachments },
    preview: `${head.join("\n")}\n\n${body}`,
  }, files(attached));
}

export interface WebRequest extends Given {
  method: string;
  url: string;
  headers?: Record<string, string>;
  body: string;
  check?: { url: string; text: string };
}

export function requestAction(id: string, request: WebRequest): Action {
  const { method, url, headers = {}, body, check, ...more } = request;
  const parts = [
    [`${method} ${url}`, ...Object.entries(headers).map(([name, value]) => `${name}: ${value}`)].join("\n"),
    body,
    ...(check ? [`Afterwards Dobby looks for “${check.text}” at ${check.url}.`] : []),
  ];
  return finish(id, { title: `${method} request to ${new URL(url).host}`, destination: url, ...more }, {
    tool: "web_request",
    verb: "change",
    payload: { method, url, headers, body, check_url: check?.url ?? "", check_text: check?.text ?? "" },
    preview: parts.join("\n\n"),
  });
}

export interface ToolCall extends Given {
  name: string;
  system: string;
  values: Record<string, unknown>;
}

export function toolAction(id: string, call: ToolCall): Action {
  const { name, system, values, ...more } = call;
  return finish(id, { title: `${name} in ${system}`, ...more }, {
    tool: "mcp",
    verb: "change",
    payload: { connection_id: "co_fleet", tool: name, arguments: values },
    preview: `${name} in ${system}\n${JSON.stringify(values, null, 2)}`,
  });
}

function finish(id: string, given: Given, made: Pick<Action, "tool" | "verb" | "payload" | "preview">, attached = ""): Action {
  const { replaces, title = "", ...more } = given;
  const complete = action(id, title, { ...made, ...more, fingerprint: hash(`${id} ${made.preview} ${more.terms ?? ""}`) });
  if (!replaces) return complete;
  const before = { content: replaces.preview, destination: replaces.destination, terms: replaces.terms };
  const after = { content: complete.preview, destination: complete.destination, terms: complete.terms };
  complete.replaces_id = replaces.id;
  complete.changes = (["content", "destination", "terms"] as const)
    .filter((field) => before[field] !== after[field])
    .map((field) => ({ field, before: before[field], after: after[field] }));
  if (attached) complete.changes.push({ field: "attachments", before: "", after: attached });
  return complete;
}
