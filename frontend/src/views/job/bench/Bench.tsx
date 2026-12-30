import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import type { Deliverable, DeliverableContent } from "@/api/contract";
import { useDeliverableContent } from "@/api/deliverables";
import { TextButton } from "@/components/Button";
import { BlankChoice } from "@/components/Blank";
import { PatchFor } from "@/components/Patches";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { Tabs } from "@/components/Tabs";
import type { Answers } from "@/lib/clauses";
import { answersIn, claimsOf } from "@/lib/clauses";
import { past } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { EvidenceRail } from "../evidence/EvidenceRail";
import { OutcomeOrNotice } from "../Outcome";
import { useProof } from "../proof";
import { DiffSheet } from "../sheet/DiffSheet";
import { EditSheet } from "../sheet/EditSheet";
import { ManuscriptSheet } from "../sheet/ManuscriptSheet";
import { NoPreview } from "../sheet/NoPreview";
import { PagesSheet } from "../sheet/PagesSheet";
import { SiteSheet } from "../sheet/SiteSheet";
import { shapesOf, slidesOfClaims } from "../sheet/shape";
import { WorkbookSheet } from "../sheet/WorkbookSheet";
import styles from "./Bench.module.css";
import { NothingWritten } from "./NothingWritten";
import { Tools } from "./Tools";

/** The middle and the right: the work itself, with the evidence for it alongside. They scroll as one. */
export function Bench() {
  const { job, search, go } = useProof();
  const deliverable =
    job.deliverables.find((each) => each.id === search.deliverable) ??
    job.deliverables.find((each) => each.current_version > 0) ??
    job.deliverables[0];
  if (!deliverable) return <NothingWritten />;
  const failed = (id: string) => job.checks.some((check) => check.deliverable_id === id && check.status === "failed");
  return (
    <Tabs
      label="Files"
      tabs={job.deliverables.map((each) => ({ id: each.id, label: each.title, mark: failed(each.id) ? <PatchFor status="failed" /> : null }))}
      current={deliverable.id}
      onChange={(id) =>
        go({ deliverable: id, version: undefined, compare: undefined, claim: undefined, check: undefined, page: undefined, view: undefined })
      }
    >
      {(bar, panel) =>
        deliverable.current_version > 0 ? (
          <Written key={deliverable.id} deliverable={deliverable} bar={bar} panel={panel} />
        ) : (
          <NothingWritten bar={bar} deliverable={deliverable} />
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
  const { job, search, mayAct, ended } = useProof();
  const [bench, setBench] = useState<HTMLElement | null>(null);
  const [sheet, setSheet] = useState<HTMLElement | null>(null);
  // The version being edited stays on the sheet, also when Dobby saves a newer one meanwhile.
  const [edited, setEdited] = useState<number | null>(null);
  const editing = edited !== null;
  const newest = deliverable.current_version;
  const version = deliverable.versions.find((each) => each.number === (edited ?? search.version)) ?? deliverable.versions.find((each) => each.number === newest)!;
  // Whoever reads the newest version stays where they are while the next one comes.
  const follows = !editing && search.version === undefined;
  const content = useDeliverableContent(job.id, deliverable.id, version.number, follows);
  const { brief, checks } = job;
  const answers = useMemo(() => answersIn(content.data, { brief, checks }), [content.data, brief, checks]);
  const claims = useMemo(() => claimsOf(deliverable, content.data, job.claims), [deliverable, content.data, job.claims]);

  const shapes = shapesOf(deliverable, version, content.data);
  const shape = shapes.find((each) => each === search.view) ?? shapes[0]!;
  const comparing = search.compare !== undefined && search.compare < version.number;
  const slides = useMemo(
    () => (content.data && deliverable.kind === "slides" ? slidesOfClaims(content.data, version.page_count) : null),
    [content.data, deliverable.kind, version.page_count],
  );
  const canEdit = mayAct && shape === "text" && version.number === newest && !editing && content.isSuccess && !content.isPlaceholderData;

  return (
    <div ref={setBench} className={styles.bench} data-shape={editing ? "text" : shape}>
      <div className={styles.column}>
        <div className={styles.bar}>
          {bar}
          {editing ? <span className="quiet">{`Editing version ${edited}`}</span> : <Versions deliverable={deliverable} version={version.number} />}
        </div>
        <div className={styles.work}>
          <OutcomeOrNotice />
          {deliverable.stale_reason && <p className={styles.stale}>{`This no longer agrees with the rest: ${deliverable.stale_reason}`}</p>}
          {!editing && (
            <Tools deliverable={deliverable} version={version} shape={shape} shapes={shapes} canEdit={canEdit} onEdit={() => setEdited(version.number)} />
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
            ) : comparing ? (
              <DiffSheet deliverable={deliverable} version={version.number} before={search.compare!} />
            ) : (
              <Drawn shape={shape} deliverable={deliverable} content={content.data} claims={claims} answers={answers} onSheet={setSheet} />
            ),
          )}
          {version.render_note && <p className="quiet small">{version.render_note}</p>}
        </div>
      </div>
      <EvidenceRail
        sheet={sheet}
        bench={bench}
        claims={claims}
        placed={shape === "text" && !editing && !comparing}
        standing={shape === "workbook" ? checks.find((check) => check.deliverable_id === deliverable.id && check.status === "failed") : undefined}
        placeOf={slides ? (claim) => (slides.has(claim) ? `Slide ${slides.get(claim)}` : undefined) : undefined}
        empty={content.data ? ended ? "Nothing in this file cites a source." : "Nothing in this file cites a source yet." : ""}
      />
    </div>
  );
}

interface DrawnProps {
  shape: ReturnType<typeof shapesOf>[number];
  deliverable: Deliverable;
  content: DeliverableContent;
  claims: ReturnType<typeof claimsOf>;
  answers: Answers;
  onSheet: (sheet: HTMLElement | null) => void;
}

function Drawn({ shape, deliverable, content, claims, answers, onSheet }: DrawnProps) {
  const version = deliverable.versions.find((each) => each.number === content.version);
  switch (shape) {
    case "text":
      return <ManuscriptSheet deliverable={deliverable} content={content} claims={claims} answers={answers} onSheet={onSheet} />;
    case "workbook":
      return <WorkbookSheet key={content.version} content={content} onSheet={onSheet} />;
    case "site":
      return <SiteSheet deliverable={deliverable} version={content.version} onSheet={onSheet} />;
    case "pages":
      return version ? <PagesSheet deliverable={deliverable} version={version} onSheet={onSheet} /> : null;
    case "nothing":
      return <NoPreview filename={deliverable.filename} />;
  }
}

/** Which version is on the sheet. An older one says so, because it may no longer be true. */
function Versions({ deliverable, version }: { deliverable: Deliverable; version: number }) {
  const { go } = useProof();
  const now = useNow();
  const words = (each: Deliverable["versions"][number]) => `Version ${each.number}, ${past(each.created_at, now)}`;
  const older = version < deliverable.current_version;
  return (
    <span className={styles.versions}>
      {older && <TextButton onClick={() => go({ version: undefined, compare: undefined })}>{`Newest is ${deliverable.current_version}`}</TextButton>}
      {deliverable.versions.length === 1 ? (
        <span className="quiet">{words(deliverable.versions[0]!)}</span>
      ) : (
        <BlankChoice
          label="Version"
          value={String(version)}
          options={deliverable.versions.toReversed().map((each) => ({
            value: String(each.number),
            label: `${words(each)}${each.author === "agent" ? "" : `, by ${each.author}`}`,
          }))}
          onChange={(number) => go({ version: Number(number) === deliverable.current_version ? undefined : Number(number), compare: undefined })}
        />
      )}
    </span>
  );
}
