import { useNavigate } from "@tanstack/react-router";
import type { Deliverable, DeliverableVersion } from "@/api/contract";
import { downloadUrl, useTakeResult, useUnlockPassage } from "@/api/deliverables";
import type { JobSearch } from "@/app/search";
import { useSession } from "@/api/session";
import { TextButton } from "@/components/Button";
import { DownloadLink } from "@/components/DownloadLink";
import { Popover } from "@/components/Popover";
import { Problem } from "@/components/Said";
import { count, past } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { startWith } from "@/views/new-job/draft";
import { useProof } from "../proof";
import type { Shape } from "../sheet/shape";
import styles from "./Bench.module.css";
import { GiveIt } from "./GiveIt";

export interface ToolsProps {
  deliverable: Deliverable;
  version: DeliverableVersion;
  shape: Shape;
  shapes: readonly Shape[];
  canEdit: boolean;
  /** What it is compared with on the sheet: an earlier version, or 0 for what the person handed over. */
  compare: number | undefined;
  onEdit: () => void;
  onNewest: () => void;
}

const shapeWords: Record<Shape, string> = {
  text: "Show the text",
  picture: "Show the picture",
  pages: "Show the pages",
  workbook: "Show the cells",
  site: "Show the page",
  code: "Show the code",
  nothing: "",
};

/** A workbook and a picture are shown as such unless something else is asked for. */
const viewOf = (shape: Shape): JobSearch["view"] => (shape === "workbook" || shape === "picture" || shape === "nothing" ? undefined : shape);

/** Beside the tabs: which version this is, with all that can be done with it, and the way to take it along. */
export function Tools(props: ToolsProps) {
  const { deliverable, version } = props;
  const { job } = useProof();
  const isPhone = useIsPhone();
  // On a phone the names of several files need the whole line.
  if (isPhone && job.deliverables.length > 1) {
    return (
      <Popover trigger={<TextButton>More</TextButton>} title={deliverable.title} align="end">
        {(close) => (
          <div className={styles.version}>
            <Formats deliverable={deliverable} version={version.number} />
            <Version {...props} onDone={close} />
          </div>
        )}
      </Popover>
    );
  }
  return (
    <span className={styles.tools}>
      <Popover trigger={<TextButton>{`Version ${version.number}`}</TextButton>} title={deliverable.title} align="end">
        {(close) => <Version {...props} onDone={close} />}
      </Popover>
      <Download deliverable={deliverable} version={version.number} />
    </span>
  );
}

function Version({ deliverable, version, shape, shapes, compare, canEdit, onEdit, onNewest, onDone }: ToolsProps & { onDone: () => void }) {
  const { go } = useProof();
  const now = useNow();
  const { versions, locked } = deliverable;
  // A program is compared with what the person handed over, and a text with the version before.
  // For any other file they handed over, the way to what changed in it stands above it.
  const base = shapes.includes("code") ? deliverable.base : null;
  const before = versions.findLast((each) => each.number < version.number);
  const show = (patch: Parameters<typeof go>[0]) => () => {
    go(patch);
    onDone();
  };
  return (
    <div className={styles.version}>
      <ol className={styles.versions}>
        {versions.toReversed().map((each) => (
          <li key={each.number} aria-current={each.number === version.number || undefined}>
            <TextButton
              onClick={() => {
                const isNewest = each.number === deliverable.current_version;
                if (isNewest) onNewest();
                show({ version: isNewest ? undefined : each.number, compare: undefined })();
              }}
            >
              {`Version ${each.number}`}
            </TextButton>
            <span className="quiet small">
              {[past(each.created_at, now), each.author !== "agent" && `by ${each.author}`].filter(Boolean).join(", ")}
              {each.note && `. ${each.note}`}
            </span>
          </li>
        ))}
      </ol>
      <ul className={styles.verbs}>
        {/* The way back from what changed in their file stands above it. */}
        {compare === 0 ? null : compare !== undefined ? (
          <li>
            <TextButton onClick={show({ compare: undefined })}>Stop comparing</TextButton>
          </li>
        ) : (
          (before ?? base) && (
            <li>
              <TextButton onClick={show(base ? { view: undefined, compare: 0 } : { compare: before!.number })}>
                {base ? `What changed in ${base}` : `What changed since version ${before!.number}`}
              </TextButton>
            </li>
          )
        )}
        {shapes
          .filter((each) => each !== shape)
          .map((each) => (
            <li key={each}>
              <TextButton onClick={show({ view: viewOf(each), compare: undefined, page: undefined, file: undefined })}>{shapeWords[each]}</TextButton>
            </li>
          ))}
        {canEdit && (
          <li>
            <TextButton
              onClick={() => {
                onEdit();
                onDone();
              }}
            >
              Edit the text
            </TextButton>
          </li>
        )}
        <li>
          <GoOn deliverable={deliverable} version={version.number} />
        </li>
      </ul>
      {locked.length > 0 && (
        <details>
          <summary>{`Dobby does not change ${count(locked.length, "passage")}`}</summary>
          <Locked deliverable={deliverable} />
        </details>
      )}
    </div>
  );
}

/** A blank sheet for a new job, with this result on it and nothing else. */
export function GoOn({ deliverable, version, words = "Go on from this in a new job" }: { deliverable: Deliverable; version: number; words?: string }) {
  const { job, mayAct } = useProof();
  const navigate = useNavigate();
  const take = useTakeResult();
  const me = useSession().data?.person?.id ?? "";
  if (!mayAct) return null;
  const start = () =>
    take.mutate(
      { job_id: job.id, deliverable_id: deliverable.id, version },
      {
        onSuccess: (file) => {
          startWith(file, me);
          void navigate({ to: "/new" });
        },
      },
    );
  return (
    <>
      <TextButton aria-disabled={take.isPending || undefined} onClick={() => !take.isPending && start()}>
        {words}
      </TextButton>
      {take.error && <Problem error={take.error} />}
    </>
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

/** The same in another form. An earlier version has none that is known to agree with it. */
const formsOf = (all: readonly Deliverable[], { id, current_version: newest }: Deliverable, version: number): Deliverable[] =>
  version === newest ? all.filter((each) => each.same_as === id && each.current_version > 0) : [];

function Download({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { job } = useProof();
  const { formats } = deliverable;
  if (deliverable.kind !== "interactive" && formats.length < 2 && formsOf(job.deliverables, deliverable, version).length === 0) {
    return <DownloadLink href={downloadUrl(job.id, deliverable.id, version, formats[0])}>Download</DownloadLink>;
  }
  return (
    <Popover trigger={<TextButton>Download</TextButton>} title={`Download version ${version}`} align="end">
      <Formats deliverable={deliverable} version={version} />
    </Popover>
  );
}

function Formats({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { job } = useProof();
  const { formats } = deliverable;
  const isPage = deliverable.kind === "interactive";
  const others = formsOf(job.deliverables, deliverable, version);
  return (
    <>
      <ul className={styles.formats}>
        {(formats.length > 0 ? formats : [undefined]).map((format) => (
          <li key={format ?? "file"}>
            <DownloadLink href={downloadUrl(job.id, deliverable.id, version, format)}>
              {format === "html" && isPage ? "Download the page" : (formatWords[format ?? ""] ?? (others.length > 0 ? deliverable.filename : (format ?? "Download")))}
            </DownloadLink>
          </li>
        ))}
        {others.map((each) => (
          <li key={each.id}>
            <DownloadLink href={downloadUrl(job.id, each.id, each.current_version, each.formats[0])}>{each.filename}</DownloadLink>
          </li>
        ))}
      </ul>
      {isPage && <GiveIt printed={formats.includes("pdf")} />}
    </>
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
