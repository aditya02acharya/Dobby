import type { Deliverable, DeliverableContent, DeliverableVersion, Spot } from "@/api/contract";

/** The ways to show a file. Each is as close as this page can come to what will be delivered. */
export type Shape = "text" | "picture" | "pages" | "workbook" | "site" | "code" | "nothing";

type Named = Pick<Deliverable, "media_type" | "filename">;

/** One that runs, whatever it is for. */
export const isPage = ({ media_type: type }: Pick<Deliverable, "media_type">): boolean => type === "text/html";

/** Whether it can be read while it is being written. The source of a page or of a picture is nothing to look at. Subtitles are called plain text as well, and their lines mean something. */
export const isProse = ({ media_type: type, filename }: Named): boolean => type === "text/markdown" || (type === "text/plain" && !/\.(?!(?:txt|text|md|markdown)$)[^.\s]+$/i.test(filename));

/** Whether a file is shown as a text, so that its words can be marked. */
export const isText = (file: Pick<Deliverable, "kind"> & Named): boolean => file.kind !== "slides" && isProse(file);

const IN_CELLS = /sheet|csv|tab-/;

/** The file of which this is another form, such as a picture as SVG. They share a tab, and each can be downloaded. */
export const originalOf = <T extends Pick<Deliverable, "id" | "same_as">>(file: T, all: readonly T[]): T | undefined =>
  file.same_as === null ? undefined : all.find(({ id }) => id === file.same_as);

/** Whether what is on the sheet, or one press from it, can mark a place of this kind. */
export function marks(file: Deliverable, { kind: place, version, path, start, text_start: at }: Spot): boolean {
  const { media_type: type, versions } = file;
  const isPicture = type.startsWith("image/");
  switch (place) {
    case "words":
      return at !== null && isText(file);
    case "cells":
      return IN_CELLS.test(type);
    case "lines":
      return !isProse(file) && !isPicture && !IN_CELLS.test(type);
    case "page":
      return isPicture || (!/html|zip/.test(type) && versions.some(({ number, page_count: pages }) => number === version && pages >= (start ?? 1)));
    case "file":
      return path === "" || type === "application/zip";
    default:
      return false;
  }
}

/** Every way that works for this version, the most fitting first. */
export function shapesOf(
  deliverable: Pick<Deliverable, "kind"> & Named,
  version: Pick<DeliverableVersion, "page_count"> | undefined,
  content: Pick<DeliverableContent, "text" | "sheet"> | undefined,
  /** Whether a zip has a page to open. A program or a set of files has none. */
  hasSite = true,
): Shape[] {
  if (isPage(deliverable)) return ["site", "code"];
  if (deliverable.media_type === "application/zip") return hasSite ? ["site", "code"] : ["code"];
  const hasPages = (version?.page_count ?? 0) > 0;
  if (content && content.sheet.length > 0) return hasPages ? ["workbook", "pages"] : ["workbook"];
  // A picture drawn in words is still a picture. Those words are one press away.
  if (deliverable.media_type.startsWith("image/")) return content?.text ? ["picture", "code"] : ["picture"];
  // Text for another program, such as a calendar: line by line, as it is.
  if (content?.text && !isProse(deliverable)) return ["code"];
  const shapes: Shape[] = [];
  if (content?.text) shapes.push("text");
  if (hasPages) shapes.push("pages");
  // What matters on a slide is how it looks, and its text alone does not say.
  if (deliverable.kind === "slides") shapes.reverse();
  return shapes.length > 0 ? shapes : ["nothing"];
}
