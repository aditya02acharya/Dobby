import type { Claim, Deliverable, DeliverableContent } from "@/api/contract";
import type { Answers } from "@/lib/clauses";
import { CodeSheet } from "./CodeSheet";
import { ManuscriptSheet } from "./ManuscriptSheet";
import { NoPreview } from "./NoPreview";
import { PagesSheet } from "./PagesSheet";
import { PictureSheet } from "./PictureSheet";
import type { Shape } from "./shape";
import { SiteSheet } from "./SiteSheet";
import { WorkbookSheet } from "./WorkbookSheet";

export interface DrawnProps {
  shape: Shape;
  deliverable: Deliverable;
  content: DeliverableContent;
  claims: readonly Claim[];
  answers: Answers;
  /** There is a newer version of the page that runs here. */
  onNew?: (() => void) | undefined;
}

/** One version of a file, in the way that comes closest to what will be delivered. */
export function Drawn({ shape, deliverable, content, claims, answers, onNew }: DrawnProps) {
  const version = deliverable.versions.find((each) => each.number === content.version);
  switch (shape) {
    case "text":
      return <ManuscriptSheet deliverable={deliverable} content={content} claims={claims} answers={answers} />;
    case "picture":
      return version ? <PictureSheet key={content.version} deliverable={deliverable} version={version} /> : null;
    case "workbook":
      return <WorkbookSheet key={content.version} content={content} />;
    case "site":
      return <SiteSheet deliverable={deliverable} claims={claims} version={content.version} onNew={onNew} />;
    case "code":
      return <CodeSheet key={content.version} deliverable={deliverable} content={content} />;
    case "pages":
      return version ? <PagesSheet deliverable={deliverable} version={version} /> : null;
    case "nothing":
      return <NoPreview filename={deliverable.filename} />;
  }
}
