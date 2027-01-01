import { useNavigate } from "@tanstack/react-router";
import type { Deliverable, DeliverableVersion, JobDetail } from "@/api/contract";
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
import { isPage } from "../sheet/shape";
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
      <span className={styles.tools}>
        <First deliverable={deliverable} version={version.number} button="lesser" />
        <Popover trigger={<TextButton>More</TextButton>} title={deliverable.title} align="end">
          {(close) => (
            <div className={styles.version}>
              <Formats deliverable={deliverable} version={version.number} />
              <Version {...props} onDone={close} />
            </div>
          )}
        </Popover>
      </span>
    );
  }
  return (
    <span className={styles.tools}>
      <First deliverable={deliverable} version={version.number} button="lesser" />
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

interface Way {
  href: string;
  words: string;
}
interface Ways {
  /** What somebody does with it first, where that is not to read it here. */
  first: Way | null;
  rest: Way[];
}

/**
 * Every form in which a version can be taken along. The same in another file is one of them, for the
 * newest version: an earlier one has none that is known to agree with it, nor is one offered that was
 * left behind by a change. A page for paper is printed where it runs, by the page itself.
 */
export function waysOf({ id: job, deliverables }: Pick<JobDetail, "id" | "deliverables">, file: Deliverable, version: number): Ways {
  const others = version === file.current_version ? deliverables.filter((each) => each.same_as === file.id && each.current_version > 0 && !each.stale_reason) : [];
  const own = (file.formats.length > 0 ? file.formats : [undefined]).map((format) => ({
    format,
    href: downloadUrl(job, file.id, version, format),
    words: format === "html" && isPage(file) ? "Download the page" : (formatWords[format ?? ""] ?? (others.length > 0 ? file.filename : (format ?? "Download"))),
  }));
  const all = [...own, ...others.map((each) => ({ format: each.formats[0], href: downloadUrl(job, each.id, each.current_version, each.formats[0]), words: each.filename }))];
  const wanted = file.used === "elsewhere" ? all[0] : file.used === "paper" && !isPage(file) ? all.find(({ format }) => format === "pdf") : undefined;
  return {
    first: wanted ? { href: wanted.href, words: file.used === "paper" ? "PDF to print" : "Download" } : null,
    rest: all.filter((each) => each !== wanted),
  };
}

interface TakenProps {
  deliverable: Deliverable;
  version: number;
  /** How large, where it is a button. */
  button?: "usual" | "lesser" | undefined;
}

function First({ deliverable, version, button }: TakenProps) {
  const { job } = useProof();
  const { first } = waysOf(job, deliverable, version);
  return first && <DownloadLink href={first.href} button={button}>{first.words}</DownloadLink>;
}

/** What comes first as a button, and every other way one press behind. */
export function Taking(props: TakenProps) {
  return (
    <>
      <First {...props} />
      <Download {...props} />
    </>
  );
}

function Download({ deliverable, version }: TakenProps) {
  const { job } = useProof();
  const { first, rest } = waysOf(job, deliverable, version);
  if (rest.length === 0) return null;
  if (!first && !isPage(deliverable) && rest.length === 1) return <DownloadLink href={rest[0]!.href}>Download</DownloadLink>;
  return (
    <Popover trigger={<TextButton>{first ? "Other formats" : "Download"}</TextButton>} title={`Download version ${version}`} align="end">
      <Formats deliverable={deliverable} version={version} />
    </Popover>
  );
}

function Formats({ deliverable, version }: TakenProps) {
  const { job } = useProof();
  return (
    <>
      <ul className={styles.formats}>
        {waysOf(job, deliverable, version).rest.map(({ href, words }) => (
          <li key={href}>
            <DownloadLink href={href}>{words}</DownloadLink>
          </li>
        ))}
      </ul>
      {isPage(deliverable) && <GiveIt printed={deliverable.formats.includes("pdf")} />}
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
