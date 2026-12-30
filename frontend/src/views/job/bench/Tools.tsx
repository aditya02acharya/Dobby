import type { Deliverable, DeliverableVersion } from "@/api/contract";
import { downloadUrl, useUnlockPassage } from "@/api/deliverables";
import { TextButton } from "@/components/Button";
import { DownloadLink } from "@/components/DownloadLink";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import { useProof } from "../proof";
import type { Shape } from "../sheet/shape";
import styles from "./Bench.module.css";

export interface ToolsProps {
  deliverable: Deliverable;
  version: DeliverableVersion;
  shape: Shape;
  shapes: readonly Shape[];
  canEdit: boolean;
  onEdit: () => void;
}

const shapeWords: Record<Shape, string> = {
  text: "Show the text",
  pages: "Show the pages",
  workbook: "Show the cells",
  site: "Show the website",
  nothing: "",
};

/** What can be done with the file on the sheet, printed just above it. */
export function Tools({ deliverable, version, shape, shapes, canEdit, onEdit }: ToolsProps) {
  const { search, go } = useProof();
  const other = shapes.find((each) => each !== shape);
  const before = deliverable.versions.findLast((each) => each.number < version.number);
  const comparing = search.compare !== undefined;
  const locked = deliverable.locked;
  return (
    <div className={styles.tools}>
      {comparing ? (
        <TextButton onClick={() => go({ compare: undefined })}>Stop comparing</TextButton>
      ) : (
        <>
          {before && <TextButton onClick={() => go({ compare: before.number })}>{`Changes since version ${before.number}`}</TextButton>}
          {other && <TextButton onClick={() => go({ view: other === "pages" ? "pages" : "text", page: undefined })}>{shapeWords[other]}</TextButton>}
          {canEdit && <TextButton onClick={onEdit}>Edit the text</TextButton>}
        </>
      )}
      {locked.length > 0 && (
        <Popover trigger={<TextButton className="ink">{count(locked.length, "settled passage")}</TextButton>} title="Dobby does not change these">
          <Locked deliverable={deliverable} />
        </Popover>
      )}
      <Download deliverable={deliverable} version={version.number} />
    </div>
  );
}

const formatWords: Record<string, string> = {
  docx: "Word document",
  pdf: "PDF",
  md: "Plain text with its marks",
  xlsx: "Excel workbook",
  pptx: "PowerPoint slides",
  zip: "Everything, in one zip file",
  html: "Web page",
  csv: "CSV",
};

function Download({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { job } = useProof();
  const { formats } = deliverable;
  if (formats.length < 2) {
    return <DownloadLink href={downloadUrl(job.id, deliverable.id, version, formats[0])}>Download</DownloadLink>;
  }
  return (
    <Popover trigger={<TextButton>Download</TextButton>} title={`Download version ${version}`} align="end">
      <ul className={styles.formats}>
        {formats.map((format) => (
          <li key={format}>
            <DownloadLink href={downloadUrl(job.id, deliverable.id, version, format)}>{formatWords[format] ?? format}</DownloadLink>
          </li>
        ))}
      </ul>
    </Popover>
  );
}

function Locked({ deliverable }: { deliverable: Deliverable }) {
  const { job, mayAct } = useProof();
  const unlock = useUnlockPassage(job.id, deliverable.id);
  return (
    <ul className={styles.locked}>
      {deliverable.locked.map((passage) => (
        <li key={passage.id}>
          <blockquote>{passage.removed ? <del>{passage.text}</del> : passage.text}</blockquote>
          {(passage.removed || passage.reason) && <p className="quiet small">{passage.removed ? "This was taken out, and stays out." : passage.reason}</p>}
          {mayAct && (
            <TextButton disabled={unlock.isPending} onClick={() => unlock.mutate(passage.id)}>
              {passage.removed ? "Let Dobby bring it back" : "Let Dobby change it"}
            </TextButton>
          )}
        </li>
      ))}
      {unlock.error && <Problem error={unlock.error} />}
    </ul>
  );
}
