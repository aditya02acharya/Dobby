import type { JobFixture } from "./build.ts";

// Pictures of pages and a small website, drawn here because the real ones come from the sandbox.

const escape = (text: string) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;");
const plain = (line: string) => escape(line.replace(/\[\^c\d+\]|[*#|]/g, "").trim());

function wrapped(text: string, width: number): string[] {
  const lines: string[] = [""];
  for (const word of text.split(/\s+/)) {
    if (`${lines.at(-1)} ${word}`.length > width) lines.push(word);
    else lines[lines.length - 1] = `${lines.at(-1)} ${word}`.trim();
  }
  return lines;
}

function slide(text: string): string {
  const [heading = "", ...rest] = text.trim().split("\n").filter((line) => line && !line.startsWith("Notes:"));
  const title = wrapped(plain(heading), 26);
  const lines = title.map((line, index) => `<text x="80" y="${170 + index * 76}" font-size="64" font-weight="700">${line}</text>`);
  const bars = [58, 61, 60, 66, 71, 74].map((height, index) => `<rect x="${80 + index * 96}" y="${620 - height * 3}" width="72" height="${height * 3}" fill="${index > 2 ? "#1b4965" : "#9db4c0"}"/>`);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720" font-family="Georgia, serif"><rect width="1280" height="720" fill="#fff"/>${lines.join("")}<g>${bars.join("")}</g><text x="80" y="680" font-size="22">${plain(rest.join(" "))}</text></svg>`;
}

function sheetOfPaper(text: string, page: number): string {
  const lines = text
    .split("\n")
    .filter((line) => line.trim() && !/^\|[-|: ]+\|$/.test(line))
    .flatMap((line) => wrapped(plain(line), 78).map((part) => ({ part, bold: line.startsWith("#") })))
    .slice((page - 1) * 38, page * 38);
  const drawn = lines.map(({ part, bold }, index) => `<text x="86" y="${110 + index * 26}" font-size="16"${bold ? ' font-weight="700"' : ""}>${part}</text>`);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 794 1123" width="794" height="1123" font-family="Georgia, serif"><rect width="794" height="1123" fill="#fff"/>${drawn.join("")}<text x="397" y="1080" font-size="14" text-anchor="middle">${page}</text></svg>`;
}

/** A page as an SVG picture, or nothing if that version has no such page. */
export function pagePicture(job: JobFixture, deliverable: string, version: number, page: number): string | null {
  const known = job.detail.deliverables.find((each) => each.id === deliverable);
  const pages = known?.versions.find((each) => each.number === version)?.page_count ?? 0;
  const text = job.contents.find((each) => each.deliverable_id === deliverable && each.version === version)?.text ?? "";
  if (!known || page < 1 || page > pages) return null;
  if (job.pictures?.[deliverable]) return job.pictures[deliverable];
  if (known.media_type === "image/svg+xml") return text;
  return known.kind === "slides" ? slide(text.split("\n---\n")[page - 1] ?? "") : sheetOfPaper(text, page);
}

/** Stands in for any picture that a text shows. */
export const photograph =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 240" width="640" height="240"><rect width="640" height="240" fill="#c4ced3"/><path d="M0 190h640v50H0z" fill="#7d8a91"/><path d="M60 100h170v80H60zM260 100h170v80H260z" fill="#8a1c2b"/><path d="M75 112h140v28H75zM275 112h140v28H275z" fill="#dfe6e9"/><path d="M500 130h70v50h-70zM565 135l45-60 8 6-40 62z" fill="#c98a1b"/></svg>';

export const site: Record<string, { type: string; body: string }> = {
  "index.html": {
    type: "text/html",
    body: `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Closed stops</title><link rel="stylesheet" href="site.css">
<h1>Is my stop closed?</h1><label>Stop name <input id="q" type="search"></label><ul id="stops"><li>Canal Street, until 9 January<li>Tollgate North, until 30 January<li>Harle Road, until further notice</ul>
<script src="site.js"></script></html>`,
  },
  "site.css": { type: "text/css", body: "body{font:18px/1.5 sans-serif;max-width:34rem;margin:2rem auto;padding:0 1rem}input{font:inherit;display:block;width:100%;padding:.5rem}li{padding:.5rem 0}" },
  "site.js": {
    type: "text/javascript",
    body: `q.oninput=()=>{for(const li of stops.children)li.hidden=!li.textContent.toLowerCase().includes(q.value.toLowerCase())}`,
  },
};
