import type { Action } from "@/api/contract";
import { downloadUrl } from "@/api/deliverables";

// Reads the content of an action from `preview`, never from `payload`: the preview is what the
// approval is bound to, and the server has written out every hidden character in it.

export interface ContentField {
  key: string;
  label: string;
  value: string;
}

export interface Content {
  kind: "email" | "request" | "call" | "text";
  /** What stands above the text: recipients and subject, or address and headers. */
  fields: ContentField[];
  body: string;
  /** What Dobby does afterwards to see whether it worked. It is not part of what is sent. */
  afterwards: string;
}

type Previewed = Pick<Action, "tool" | "preview"> & { payload?: Action["payload"] | undefined };

const LETTER_FIELDS: Record<string, string> = {
  From: "from",
  To: "to",
  Cc: "cc",
  "Hidden copy to": "bcc",
  Subject: "subject",
  Attached: "attached",
};

/** The preview taken apart, or the whole of it as text when it does not have the expected form. */
export function readContent(action: Previewed): Content {
  const read = { email: readLetter, web_request: readRequest, mcp: readCall }[action.tool];
  return read?.(action) ?? { kind: "text", fields: [], body: action.preview, afterwards: "" };
}

function halves(preview: string): [string[], string] {
  const gap = preview.indexOf("\n\n");
  return gap < 0 ? [preview.split("\n"), ""] : [preview.slice(0, gap).split("\n"), preview.slice(gap + 2)];
}

function readLetter({ preview }: Previewed): Content | null {
  const [head, body] = halves(preview);
  const fields = new Map<string, ContentField>();
  for (const line of head) {
    const colon = line.indexOf(": ");
    const label = line.slice(0, colon);
    const key = LETTER_FIELDS[label];
    if (key === undefined) return null;
    const earlier = fields.get(key);
    const value = line.slice(colon + 2);
    fields.set(key, { key, label, value: earlier ? `${earlier.value}\n${value}` : value });
  }
  return fields.has("to") ? { kind: "email", fields: [...fields.values()], body, afterwards: "" } : null;
}

function readRequest({ preview, payload }: Previewed): Content | null {
  const [head, rest] = halves(preview);
  const first = /^(POST|PUT|PATCH|DELETE) (\S+)$/.exec(head[0] ?? "");
  if (!first) return null;
  const headers = head.slice(1).map((line) => {
    const colon = line.indexOf(": ");
    return { key: `header ${line.slice(0, colon)}`, label: line.slice(0, colon), value: line.slice(colon + 2) };
  });
  const checked = payload?.["check_url"] ? /(?:^|\n\n)(Afterwards Dobby looks for “[\s\S]*” at \S+\.)$/.exec(rest) : null;
  return {
    kind: "request",
    fields: [
      { key: "method", label: "Method", value: first[1]! },
      { key: "address", label: "Address", value: first[2]! },
      ...headers,
    ],
    body: checked ? rest.slice(0, checked.index) : rest,
    afterwards: checked?.[1] ?? "",
  };
}

function readCall({ preview }: Previewed): Content | null {
  const [, tool, system, body] = /^(\S+) in ([^\n]+)\n([\s\S]*)$/.exec(preview) ?? [];
  if (tool === undefined || system === undefined || body === undefined) return null;
  return {
    kind: "call",
    fields: [
      { key: "tool", label: "Tool", value: tool },
      { key: "system", label: "System", value: system },
    ],
    body,
    afterwards: "",
  };
}

export interface AttachedFile {
  name: string;
  /** What is attached is an export of this version of a deliverable. */
  version: number;
  size: number;
}

/** "report.pdf (version 2 of “Report”, 84,210 bytes)" */
export function readAttached(line: string): AttachedFile | null {
  const [, name, version, bytes] = /^(.+) \(version (\d+) of “.*”, ([\d,]+) bytes\)$/.exec(line) ?? [];
  if (name === undefined || version === undefined || bytes === undefined) return null;
  return { name, version: Number(version), size: Number(bytes.replaceAll(",", "")) };
}

/** The values of a JSON object when each is a word, a number or a list of them. Such content reads best as a table. */
export function readValues(body: string): { name: string; value: string }[] | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return null;
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) return null;
  const rows = Object.entries(parsed).map(([name, value]) => ({ name, value: plain(value) }));
  return rows.length > 0 && rows.every((row): row is { name: string; value: string } => row.value !== null) ? rows : null;
}

function plain(value: unknown): string | null {
  if (value === null) return "nothing";
  if (Array.isArray(value)) {
    const items = value.map((item: unknown) => (Array.isArray(item) ? null : plain(item)));
    return items.every((item) => item !== null) ? items.join(", ") : null;
  }
  if (typeof value === "boolean") return value ? "yes" : "no";
  return typeof value === "string" || typeof value === "number" ? String(value) : null;
}

/**
 * Where each attached file can be fetched, in the order of the preview. The payload says which
 * version of which result it was made from.
 */
export function attachedFiles(job: string, { payload }: Pick<Action, "payload">): (string | null)[] {
  const attachments: unknown = payload["attachments"];
  if (!Array.isArray(attachments)) return [];
  return attachments.map((note: unknown) => {
    if (typeof note !== "object" || note === null) return null;
    const { deliverable_id: deliverable, version, format } = note as Record<string, unknown>;
    if (typeof deliverable !== "string" || typeof version !== "number") return null;
    return downloadUrl(job, deliverable, version, typeof format === "string" ? format : "");
  });
}
