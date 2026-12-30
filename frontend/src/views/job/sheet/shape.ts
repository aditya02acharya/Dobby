import type { Deliverable, DeliverableContent, DeliverableVersion } from "@/api/contract";

/** The ways to show a file. Each is as close as this page can come to what will be delivered. */
export type Shape = "text" | "pages" | "workbook" | "site" | "nothing";

const WEBSITES = new Set(["text/html", "application/zip"]);

/** Every way that works for this version, the most fitting first. */
export function shapesOf(
  deliverable: Pick<Deliverable, "kind" | "media_type">,
  version: Pick<DeliverableVersion, "page_count"> | undefined,
  content: Pick<DeliverableContent, "text" | "sheet"> | undefined,
): Shape[] {
  if (WEBSITES.has(deliverable.media_type)) return ["site"];
  const hasPages = (version?.page_count ?? 0) > 0;
  if (content && content.sheet.length > 0) return hasPages ? ["workbook", "pages"] : ["workbook"];
  const shapes: Shape[] = [];
  if (content?.text) shapes.push("text");
  if (hasPages) shapes.push("pages");
  // What matters on a slide is how it looks, and its text alone does not say.
  if (deliverable.kind === "slides") shapes.reverse();
  return shapes.length > 0 ? shapes : ["nothing"];
}

/**
 * Which slide each claim is on. The text has a rule between slides. When there are more pages than
 * that, a long table went on to another slide and the numbers would be wrong, so there are none.
 */
export function slidesOfClaims(content: DeliverableContent, pages: number): ReadonlyMap<number, number> {
  const text = content.text ?? "";
  const breaks = Array.from(text.matchAll(/^---+[ \t]*$/gm), (match) => match.index);
  if (breaks.length + 1 !== pages) return new Map();
  const slides = new Map<number, number>();
  for (const mark of content.marks) {
    if (!slides.has(mark.claim_number)) slides.set(mark.claim_number, breaks.filter((at) => at < mark.start).length + 1);
  }
  return slides;
}
