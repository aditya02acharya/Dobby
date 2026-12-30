import type { FileInfo, JobDetail, Look, Material, MaterialChange, MaterialIn, Peek } from "../src/api/contract.ts";
import { file, hash, material, receipt } from "./build.ts";
import { Refusal } from "./refusal.ts";

// What a person hands over. The server reads files properly; here the ending, the name and the lines
// of a text have to do. "scan", "locked" and ".env" in a name stand for what Dobby cannot read or hides.

const files = new Map<string, { info: FileInfo; body: Buffer }>();

const LANGUAGES: Record<string, string> = { py: "Python", js: "JavaScript", ts: "TypeScript", go: "Go", java: "Java", sql: "SQL" };
const TYPES: Record<string, string> = { png: "image/png", jpg: "image/jpeg", pdf: "application/pdf", zip: "application/zip", csv: "text/csv" };

const endingOf = (name: string) => /\.(\w+)$/.exec(name)?.[1]?.toLowerCase() ?? "";
const number = new Intl.NumberFormat("en-US");

function receiptOf(name: string, body: Buffer): FileInfo["receipt"] {
  const ending = endingOf(name);
  if (ending === "pdf") return receipt("12 pages", { unit: "page", total: 12, missing: /scan/i.test(name) ? [{ text: "Pages 4 to 9 are scans.", act: "" }] : [] });
  if (/^(pp|po)t/.test(ending)) return receipt("14 slides, 9 layouts", { unit: "slide", total: 14 });
  if (ending === "zip") return receipt("214 files, Python", { unit: "file", total: 214, missing: [{ text: "It needs Django, which is not here.", act: "packages" }], secrets: [{ kind: "password", member: ".env", line: 2, last: "" }, { kind: "token", member: ".env", line: 3, last: "9f2c" }] });
  if (/^(png|jpe?g|docx|xlsx)$/.test(ending)) return receipt("");
  const lines = body.toString("utf8").replace(/\n$/, "").split("\n").length;
  return receipt(`${number.format(lines)} line${lines === 1 ? "" : "s"}${LANGUAGES[ending] ? ` of ${LANGUAGES[ending]}` : ""}`, { unit: "line", total: lines });
}

export function takeIn(id: string, name: string, how: string, body: Buffer, now: string): FileInfo {
  if (body.length > 25_000_000) throw new Refusal(413, "too_large", `${name} is larger than this server accepts.`);
  const locked = /locked/i.test(name) ? { readable: false, note: "It has a password. Add a copy without one." } : {};
  const info = file(id, name, {
    size_bytes: body.length,
    uploaded_at: now,
    sha256: hash(name),
    media_type: TYPES[endingOf(name)] ?? "text/plain",
    receipt: receiptOf(name, body),
    origin: { how, job_id: null, job_title: "", deliverable_id: null, version: null, partial: false },
    ...locked,
  });
  files.set(id, { info, body });
  return info;
}

const bodyOf = (id: string) => files.get(id)?.body;
/** Its text as it came. Files of the story have the same few rows, whatever they are called. */
export const kept = (id: string) => ({ type: files.get(id)?.info.media_type ?? "text/csv", body: bodyOf(id)?.toString("utf8") ?? "fleet number,route\n1201,14\n" });
const infoOf = (id: string, detail?: JobDetail): FileInfo | undefined => files.get(id)?.info ?? detail?.materials.find((each) => each.id === id);

export function peekAt(id: string, jobs: readonly JobDetail[]): Peek {
  const info = infoOf(id) ?? jobs.flatMap(({ materials }) => materials).find((each) => each.id === id);
  const nothing: Peek = { kind: "nothing", text: "", sheets: [], members: [], more: 0 };
  if (!info) return nothing;
  const ending = endingOf(info.name);
  const text = bodyOf(id)?.toString("utf8").split("\n").slice(0, 60).join("\n");
  if (info.media_type.startsWith("image/")) return { ...nothing, kind: "picture" };
  if (ending === "zip") {
    const members = ["shop/README.md", "shop/manage.py", "shop/fares/zones.py", "shop/fares/tests/test_zones.py"].map((path, index) => ({ path, size_bytes: 900 * (index + 1) }));
    return { ...nothing, kind: "project", members, more: 210 };
  }
  if (ending === "csv") {
    const rows = (text ?? "fleet number,route\n1201,14").split("\n").slice(0, 5).map((row) => row.split(","));
    return { ...nothing, kind: "table", sheets: [{ name: "", rows, formulas: {}, truncated: true }] };
  }
  if (ending === "pdf") return { ...nothing, kind: "pages", text: "Zone study\n\nThis study compares the present four fare zones with two and with a flat fare." };
  return { ...nothing, kind: LANGUAGES[ending] ? "code" : "text", text: text ?? 'def fare(zone, rates):\n    return rates[zone]\n' };
}

export const boardLook: Look = {
  kind: "slides",
  way: "fill",
  colours: [["accent1", "#0B3C49"], ["light1", "#F2EFE8"], ["accent2", "#E4572E"], ["accent3", "#F3A712"], ["accent4", "#7D9D7C"]].map(([name = "", value = ""]) => ({ name, value })),
  heading: { face: "Georgia", installed: true },
  body: { face: "Gotham", installed: false },
  ratio: 16 / 9,
  layouts: [
    { name: "Title", background: "#0B3C49", boxes: [{ role: "title", x: 0.08, y: 0.35, w: 0.8, h: 0.2 }, { role: "body", x: 0.08, y: 0.6, w: 0.5, h: 0.1 }] },
    { name: "Point and picture", background: "#F2EFE8", boxes: [{ role: "title", x: 0.06, y: 0.08, w: 0.88, h: 0.14 }, { role: "body", x: 0.06, y: 0.28, w: 0.42, h: 0.6 }, { role: "picture", x: 0.52, y: 0.28, w: 0.42, h: 0.6 }] },
    { name: "Two columns", background: "#F2EFE8", boxes: [{ role: "title", x: 0.06, y: 0.08, w: 0.88, h: 0.14 }, { role: "body", x: 0.06, y: 0.28, w: 0.42, h: 0.6 }, { role: "body", x: 0.52, y: 0.28, w: 0.42, h: 0.6 }] },
  ],
  notes: [],
};

/** The one after the highest: on the start sheet somebody may have removed what had an earlier one. */
const letterAfter = (materials: readonly Material[]) => String.fromCharCode(Math.max(64, ...materials.map(({ letter }) => letter.charCodeAt(0))) + 1);

/** Adds items to a job and returns their letters. */
export function addTo(detail: JobDetail, wanted: readonly MaterialIn[], now: string, command: string | null): string[] {
  return wanted.map((each) => {
    const info = infoOf(each.file_id, detail);
    if (!info) throw new Refusal(422, "invalid", "An attached file is no longer there, or someone else uploaded it. Attach it again.");
    const letter = each.letter ?? letterAfter(detail.materials);
    const old = detail.materials.find((one) => one.letter === each.replaces);
    const use = each.use ?? each.guess ?? old?.use ?? "facts";
    detail.materials.push(
      material(letter, info.name, {
        ...info,
        use,
        use_origin: each.use ? "chosen" : each.guess ? "guessed" : (old?.use_origin ?? "default"),
        quotable: each.quotable ?? (use !== "look" && use !== "background"),
        show_secrets: each.show_secrets ?? false,
        added_at: now,
        command_id: command,
      }),
    );
    if (old) old.replaced_by = letter;
    return letter;
  });
}

export function changeIn(detail: JobDetail, letter: string, wanted: MaterialChange): Material {
  const item = detail.materials.find((each) => each.letter === letter);
  if (!item) throw new Refusal(404, "not_found", `This job has no material ${letter}. Reload the job.`);
  if (wanted.removed) {
    if (letter === "C") throw new Refusal(409, "conflict", "C is cited, so it stays with the job. Set it to “Know it, do not quote it” if nothing may rest on it any more.");
    detail.materials.splice(detail.materials.indexOf(item), 1);
  }
  if (wanted.use) Object.assign(item, { use: wanted.use, use_origin: "chosen", quotable: wanted.use !== "look" && wanted.use !== "background" });
  if (wanted.quotable !== null && wanted.quotable !== undefined) item.quotable = wanted.quotable;
  if (wanted.show_secrets !== null && wanted.show_secrets !== undefined) item.show_secrets = wanted.show_secrets;
  return item;
}
