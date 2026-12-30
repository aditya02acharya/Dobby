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
import { Brief, toConfirm } from "./brief/Brief";
import { Instruct } from "./brief/Instruct";
import { SourceReader } from "./evidence/SourceReader";
import { JobHead, Stamped } from "./JobHead";
import styles from "./JobView.module.css";
import { Limits } from "./limits/Limits";
import { Verbs } from "./limits/Verbs";
import type { About, ProofValue } from "./proof";
import { Proof, useProof } from "./proof";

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
    (patch: JobSearch) => void navigate({ search: (old) => ({ ...old, ...patch }), replace: true, resetScroll: false }),
    [navigate],
  );
  // The margins are always there on a wide screen, so only a phone has a panel to open.
  const open = useCallback((panel: JobPanel | undefined) => (isPhone ? go({ panel }) : undefined), [go, isPhone]);
  const instruct = useCallback(
    (next: About | null) => {
      setAbout(next);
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
        <DirectAnswer />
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
            <Verbs />
          </div>
        )}
        <div className={styles.body}>
          <div className={styles.margin}>
            <Brief />
            {mayAct && <Instruct asked={asked} />}
          </div>
          <Bench />
        </div>
        <Limits />
        <Bar />
      </div>
      <SourceReader />
    </Proof>
  );
}

/** At the thumb, on a phone. */
function Bar() {
  const { job, search, open, ended, mayAct } = useProof();
  const waiting = ended ? 0 : toConfirm(job.brief.clauses, job.questions.filter((question) => question.answer === null && question.asked).length);
  const { spent_usd: spent, limit_usd: limit } = job.spend;
  return (
    <PanelBar
      label="Beside the sheet"
      open={search.panel ?? null}
      onOpen={(panel) => open(panel ?? undefined)}
      items={[
        { id: "brief", label: "Brief", note: waiting > 0 ? `${waiting} to confirm` : undefined },
        { id: "evidence", label: "Evidence" },
        { id: "limits", label: formatMoney(spent), note: limit === null ? "no limit" : `of ${formatMoney(limit)}` },
        ...(mayAct ? [{ id: "instruct" as const, label: ended ? "Revise" : "Instruct", ink: true }] : []),
      ]}
    />
  );
}
