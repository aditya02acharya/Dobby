import type { Deliverable, DeliverableContent, DeliverableVersion, Spot } from "@/api/contract";

/** The ways to show a file. Each is as close as this page can come to what will be delivered. */
export type Shape = "text" | "picture" | "pages" | "workbook" | "site" | "code" | "nothing";

const PROSE = new Set(["text/markdown", "text/plain"]);
/** Files that are shown as something else than a text. */
const SHOWN_OTHERWISE = /^image\/|html|zip|sheet|csv|presentation/;

/** Whether it can be read while it is being written. The source of a page or of a picture is nothing to look at. */
export const isProse = ({ media_type: type }: Pick<Deliverable, "media_type">): boolean => PROSE.has(type);

/** Whether a file is shown as a text, so that its words can be marked. */
export const isText = ({ kind, media_type: type }: Pick<Deliverable, "kind" | "media_type">): boolean =>
  kind !== "slides" && !SHOWN_OTHERWISE.test(type) && (kind !== "software" || PROSE.has(type));

/** The file of which this is another form, such as a picture as SVG. They share a tab, and each can be downloaded. */
export const originalOf = <T extends Pick<Deliverable, "id" | "same_as">>(file: T, all: readonly T[]): T | undefined =>
  file.same_as === null ? undefined : all.find(({ id }) => id === file.same_as);

/** Whether what is on the sheet, or one press from it, can mark a place of this kind. */
export function marks({ kind, media_type: type, versions }: Deliverable, { kind: place, version, path, start, text_start: at }: Spot): boolean {
  const isPicture = type.startsWith("image/");
  const hasCode = /html|zip/.test(type) || (kind === "software" && !PROSE.has(type) && !isPicture);
  switch (place) {
    case "words":
      return at !== null && isText({ kind, media_type: type });
    case "cells":
      return /sheet|csv/.test(type);
    case "lines":
      return hasCode;
    case "page":
      return isPicture || (!hasCode && versions.some(({ number, page_count: pages }) => number === version && pages >= (start ?? 1)));
    case "file":
      return path === "" || type === "application/zip";
    default:
      return false;
  }
}

/** Every way that works for this version, the most fitting first. */
export function shapesOf(
  deliverable: Pick<Deliverable, "kind" | "media_type">,
  version: Pick<DeliverableVersion, "page_count"> | undefined,
  content: Pick<DeliverableContent, "text" | "sheet"> | undefined,
  /** Whether a zip has a page to open. A program or a set of files has none. */
  hasSite = true,
): Shape[] {
  if (deliverable.media_type === "text/html") return ["site", "code"];
  if (deliverable.media_type === "application/zip") return hasSite ? ["site", "code"] : ["code"];
  const hasPages = (version?.page_count ?? 0) > 0;
  if (content && content.sheet.length > 0) return hasPages ? ["workbook", "pages"] : ["workbook"];
  // A picture drawn in words is still a picture. Those words are one press away.
  if (deliverable.media_type.startsWith("image/")) return content?.text ? ["picture", "code"] : ["picture"];
  if (deliverable.kind === "software" && content?.text && !PROSE.has(deliverable.media_type)) return ["code"];
  const shapes: Shape[] = [];
  if (content?.text) shapes.push("text");
  if (hasPages) shapes.push("pages");
  // What matters on a slide is how it looks, and its text alone does not say.
  if (deliverable.kind === "slides") shapes.reverse();
  return shapes.length > 0 ? shapes : ["nothing"];
}
