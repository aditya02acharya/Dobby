import { getRouteApi } from "@tanstack/react-router";
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { JobDetail } from "@/api/contract";
import { useSession } from "@/api/session";
import type { JobPanel, JobSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { LoadedJob } from "@/components/LoadedJob";
import { PanelBar } from "@/components/Panel";
import { formatMoney } from "@/lib/money";
import { useIsPhone } from "@/lib/useMediaQuery";
import { DirectAnswer } from "./answer/DirectAnswer";
import { Bench } from "./bench/Bench";
import { Brief } from "./brief/Brief";
import { Instruct } from "./brief/Instruct";
import { JobHead, Stamped } from "./JobHead";
import styles from "./JobView.module.css";
import { Limits } from "./limits/Limits";
import { Verbs } from "./limits/Verbs";
import type { About, ProofValue } from "./proof";
import { Proof, useProof } from "./proof";
import { SourceReader } from "./why/SourceReader";
import { spokenCount, spokenOf } from "./why/Speaking";

const route = getRouteApi("/shell/jobs/$id");
const ENDED = new Set<JobDetail["status"]>(["complete", "partial", "blocked", "cancelled"]);

export function JobView() {
  const { id } = route.useParams();
  return (
    <LoadedJob id={id} reading="Reading the job">
      {(job) => <Job key={job.id} job={job} />}
    </LoadedJob>
  );
}

function Job({ job }: { job: JobDetail }) {
  useTitle(job.title);
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const me = useSession().data?.person;
  const isPhone = useIsPhone();
  const [about, setAbout] = useState<About | null>(null);
  const [asked, setAsked] = useState(0);

  const go = useCallback(
    (patch: JobSearch) => void navigate({ search: (old) => ({ ...old, ...alone(patch), ...patch }), replace: true, resetScroll: false }),
    [navigate],
  );
  // The margins are always there on a wide screen, so only a phone has a panel to open.
  const open = useCallback((panel: JobPanel | undefined) => (isPhone ? go({ panel }) : undefined), [go, isPhone]);
  const instruct = useCallback(
    (next: About | null) => {
      setAbout(next && Object.keys(next).length > 0 ? next : null);
      if (!next) return;
      open("instruct");
      setAsked((times) => times + 1);
    },
    [open],
  );

  // A panel covers the lower part of the screen, so Pause and Stop have to be at the top of it.
  const controls = useRef<HTMLDivElement>(null);
  const covered = isPhone && search.panel !== undefined;
  useLayoutEffect(() => {
    const head = controls.current?.previousElementSibling?.getBoundingClientRect();
    if (covered && head && head.bottom > 0) scrollBy({ top: head.bottom });
  }, [covered]);

  const mayAct = !me || me.role === "owner" || (me.role !== "viewer" && me.name === job.requested_by);
  const ended = ENDED.has(job.status);
  const value = useMemo<ProofValue>(
    () => ({ job, search, go, open, mayAct, ended, about, instruct }),
    [job, search, go, open, mayAct, ended, about, instruct],
  );

  if (job.mode === "direct" && ended && job.deliverables.some((each) => each.current_version > 0)) {
    return (
      <Proof value={value}>
        <DirectAnswer asked={asked} />
        <SourceReader />
      </Proof>
    );
  }
  return (
    <Proof value={value}>
      <div className={styles.view} data-covered={covered || undefined}>
        <JobHead />
        {isPhone && (
          <div ref={controls} className={styles.controls}>
            <Stamped />
            {!ended && <Verbs />}
          </div>
        )}
        <div className={styles.body}>
          <div className={styles.margin}>
            <Brief />
            {mayAct && <Instruct asked={asked} />}
          </div>
          <Bench />
          {isPhone && ended && (
            <div className={styles.verdict}>
              <Verbs />
            </div>
          )}
        </div>
        <Limits />
        <Bar />
      </div>
      <SourceReader />
    </Proof>
  );
}

/** One thing is explained at a time, so choosing one lets go of the others that would stand before it. */
function alone({ claim, check, clause }: JobSearch): JobSearch {
  if (claim === undefined && check === undefined && clause === undefined) return {};
  return { why: undefined, ...(clause !== undefined && { claim: undefined }), ...(claim !== undefined && { check: undefined }) };
}

/** At the thumb, on a phone. */
function Bar() {
  const { job, search, open, ended, mayAct } = useProof();
  const looks = spokenCount(spokenOf(job, job.claims, search.deliverable ?? job.deliverables[0]?.id));
  return (
    <PanelBar
      label="Beside the sheet"
      open={search.panel ?? null}
      onOpen={(panel) => open(panel ?? undefined)}
      items={[
        { id: "brief", label: "Brief" },
        { id: "evidence", label: "Why", note: looks > 0 ? `${looks} to look at` : undefined },
        { id: "limits", label: ended ? "Details" : formatMoney(job.spend.spent_usd) },
        ...(mayAct ? [{ id: "instruct" as const, label: ended ? "Go on" : "Tell Dobby", ink: true }] : []),
      ]}
    />
  );
}
