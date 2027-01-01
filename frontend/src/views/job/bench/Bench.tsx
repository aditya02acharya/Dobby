import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import type { Deliverable, DeliverableContent } from "@/api/contract";
import { usePageContent } from "@/api/changes";
import { useDeliverableContent, useHasSite } from "@/api/deliverables";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { Tabs } from "@/components/Tabs";
import { fileOfDraft, useLiveText } from "@/events/live";
import type { Answers } from "@/lib/clauses";
import { answersIn, claimsOf } from "@/lib/clauses";
import { Decide } from "../digest/Decide";
import { useDeciding } from "../digest/deciding";
import { Suggested } from "../Suggested";
import { useProof } from "../proof";
import { ChangedThen } from "../rounds/Earlier";
import { ChangesSheet } from "../sheet/ChangesSheet";
import { CodeSheet } from "../sheet/CodeSheet";
import { Decision } from "../sheet/decision/Decision";
import { DiffSheet } from "../sheet/DiffSheet";
import { EditSheet } from "../sheet/EditSheet";
import { ManuscriptSheet } from "../sheet/ManuscriptSheet";
import { NoPreview } from "../sheet/NoPreview";
import { PageText } from "../sheet/PageText";
import { PagesSheet } from "../sheet/PagesSheet";
import { PictureSheet } from "../sheet/PictureSheet";
import { SiteSheet } from "../sheet/SiteSheet";
import { originalOf, shapesOf } from "../sheet/shape";
import { WorkbookSheet } from "../sheet/WorkbookSheet";
import styles from "./Bench.module.css";
import { Frame } from "./Frame";
import { NothingWritten } from "./NothingWritten";
import { Tools } from "./Tools";

/** The middle and the right: the work itself, with why it is so alongside. */
export function Bench() {
  const { job, search, go, ended } = useProof();
  const { digest, isPlain, at } = useDeciding();
  // Once all is answered, the file of the last question stays in view.
  const asked = (at ?? digest.asks.at(-1))?.spots[0]?.deliverable_id;
  const live = useLiveText(job.id);
  const drafted = live && fileOfDraft(job, live);
  const files = job.deliverables.filter((each) => !originalOf(each, job.deliverables));
  const named = job.deliverables.find((each) => each.id === (search.deliverable ?? asked));
  const deliverable = (named && (originalOf(named, job.deliverables) ?? named)) ?? files.find((each) => each.current_version > 0) ?? files.find(({ id }) => id === drafted) ?? files[0];
  if (!deliverable) return <NothingWritten />;
  const choice = job.choices.find((each) => each.id === search.choice);
  // Without a digest nobody has sorted what the checks found, so each that failed counts.
  const wrong = new Set(
    ended && !isPlain
      ? digest.still_to_do.flatMap(({ unchecked, spots }) => (unchecked ? [] : spots.map((spot) => spot.deliverable_id)))
      : job.checks.flatMap((check) => (check.status === "failed" ? check.deliverable_id : null)),
  );
  // As long as nothing is made, the line under the title says it for all of them.
  const hasWork = files.some((each) => each.current_version > 0);
  const stateOf = ({ id, current_version: newest }: Deliverable) => (id === drafted ? "being made" : newest > 0 ? (ended ? undefined : "draft") : ended ? "not made" : hasWork ? "not begun" : undefined);
  const isWrong = (file: Deliverable) => job.deliverables.some((each) => wrong.has(each.id) && (each === file || each.same_as === file.id));
  return (
    <Tabs
      label="Files"
      tabs={[
        ...files.map((each) => ({ id: each.id, label: each.title, isWrong: isWrong(each), state: stateOf(each) })),
        ...job.choices.map((each) => ({
          id: each.id,
          label: job.choices.length > 1 ? `Choice ${each.number}` : "Comparison",
          isWrong: each.text_says !== "",
        })),
      ]}
      current={choice?.id ?? deliverable.id}
      onChange={(id) =>
        go({ ...(job.choices.some((each) => each.id === id) ? { choice: id } : { choice: undefined, deliverable: id }), version: undefined, compare: undefined, claim: undefined, check: undefined, page: undefined, view: undefined, file: undefined })
      }
    >
      {(bar, panel) =>
        choice ? (
          <Decision choice={choice} bar={bar} panel={panel} />
        ) : deliverable.current_version > 0 ? (
          <Written key={`${deliverable.id} ${job.round}`} deliverable={deliverable} bar={bar} panel={panel} />
        ) : (
          <NothingWritten bar={bar} panel={panel} deliverable={deliverable} />
        )
      }
    </Tabs>
  );
}

interface WrittenProps {
  deliverable: Deliverable;
  bar: ReactNode;
  panel: (content: ReactNode, className?: string) => ReactNode;
}

function Written({ deliverable, bar, panel }: WrittenProps) {
  const { job, search, go, mayAct } = useProof();
  // The version being edited stays on the sheet, also when Dobby saves a newer one meanwhile.
  const [edited, setEdited] = useState<number | null>(null);
  const editing = edited !== null;
  const newest = deliverable.current_version;
  // A page that runs stays the one somebody is using, until they ask for the new one.
  const [running, setRunning] = useState(newest);
  const version = deliverable.versions.find((each) => each.number === (edited ?? search.version ?? running)) ?? deliverable.versions.find((each) => each.number === newest)!;
  // Whoever reads the newest version stays where they are while the next one comes.
  const follows = !editing && search.version === undefined;
  const content = useDeliverableContent(job.id, deliverable.id, version.number, follows);
  const hasSite = useHasSite(job.id, deliverable.id, version.number, deliverable.media_type === "application/zip");
  const { brief, checks } = job;
  const answers = useMemo(() => answersIn(content.data, { brief, checks }), [content.data, brief, checks]);
  const claims = useMemo(() => claimsOf(deliverable, content.data, job.claims), [deliverable, content.data, job.claims]);

  const shapes = shapesOf(deliverable, version, content.data, hasSite.data !== false && !hasSite.error);
  const shape = shapes.find((each) => each === search.view) ?? shapes[0]!;
  const isCode = shapes.includes("code");
  // Whoever had a program repaired looks at what was changed first, and not at its three thousand lines.
  const firstChanges = shape === "code" && search.view === undefined && deliverable.base !== null && deliverable.repairs;
  const compare = search.compare ?? (firstChanges ? 0 : undefined);
  const comparing = compare !== undefined && compare < version.number;
  const runs = shape === "site" && !comparing && search.version === undefined;
  if (running !== newest && !runs) setRunning(newest);
  const waits = runs && version.number < newest;
  // Asked for only where there can be one: a page names its list as data, and what is in a zip is not known here.
  const mayList = shape === "site" && content.isSuccess && !content.isPlaceholderData && (content.data.text === null || /application\/json/i.test(content.data.text));
  const page = usePageContent(job.id, deliverable.id, version.number, mayList);
  const canEdit = mayAct && shape === "text" && version.number === newest && !editing && content.isSuccess && !content.isPlaceholderData;

  return (
    <Frame
      shape={editing ? "text" : comparing ? "changes" : shape}
      bar={
        <>
          {bar}
          {editing ? (
            <span className="quiet">{`Editing version ${edited}`}</span>
          ) : (
            <Tools deliverable={deliverable} version={version} shape={shape} shapes={shapes} compare={compare} canEdit={canEdit} onEdit={() => setEdited(version.number)} onNewest={() => setRunning(newest)} />
          )}
        </>
      }
      beside={page.data ? <PageText page={page.data} /> : null}
    >
      <Decide />
      <ChangedThen deliverable={deliverable.id} />
      {deliverable.stale_reason && <p className={styles.stale}>{`This no longer agrees with the rest: ${deliverable.stale_reason}`}</p>}
      {!editing && !waits && version.number < newest && (
        <p className={styles.older}>
          {`This is version ${version.number}. `}
          <TextButton onClick={() => go({ version: undefined, compare: undefined })}>{`Show the newest, version ${newest}`}</TextButton>
        </p>
      )}
      {deliverable.base && !isCode && !editing && !comparing && (
        <p className={styles.older}>
          <TextButton onClick={() => go({ compare: 0 })}>{`What changed in ${deliverable.base}`}</TextButton>
        </p>
      )}
      {panel(
        content.error ? (
          <Problem error={content.error} onRetry={() => void content.refetch()} />
        ) : !content.data ? (
          <Sheet className={styles.reading}>
            <p role="status">Reading version {version.number}</p>
          </Sheet>
        ) : editing ? (
          <EditSheet deliverable={deliverable} content={content.data} onClose={() => setEdited(null)} />
        ) : comparing && compare === 0 ? (
          <ChangesSheet deliverable={deliverable} version={version.number} isCode={isCode} />
        ) : comparing ? (
          <DiffSheet deliverable={deliverable} version={version.number} before={compare} />
        ) : (
          <Drawn shape={shape} deliverable={deliverable} content={content.data} claims={claims} answers={answers} onNew={waits ? () => setRunning(newest) : undefined} />
        ),
      )}
      {version.render_note && <p className="quiet small">{version.render_note}</p>}
      <Suggested />
    </Frame>
  );
}

interface DrawnProps {
  shape: ReturnType<typeof shapesOf>[number];
  deliverable: Deliverable;
  content: DeliverableContent;
  claims: ReturnType<typeof claimsOf>;
  answers: Answers;
  /** There is a newer version of the page that runs here. */
  onNew: (() => void) | undefined;
}

function Drawn({ shape, deliverable, content, claims, answers, onNew }: DrawnProps) {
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
