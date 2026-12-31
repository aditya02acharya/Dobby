import { getRouteApi } from "@tanstack/react-router";
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { JobDetail } from "@/api/contract";
import { useRound } from "@/api/rounds";
import { useSession } from "@/api/session";
import type { JobPanel, JobSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { LoadedJob } from "@/components/LoadedJob";
import { Page, PageHead } from "@/components/Page";
import { PanelBar } from "@/components/Panel";
import { formatMoney } from "@/lib/money";
import { count, day } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { hasEnded } from "@/lib/words";
import { DirectAnswer } from "./answer/DirectAnswer";
import { Bench } from "./bench/Bench";
import { Brief, useLines } from "./brief/Brief";
import { Instruct } from "./brief/Instruct";
import { unreadOf } from "./brief/standing";
import { DecidingProvider, useDeciding } from "./digest/deciding";
import { useBeside, useBesideName } from "./digest/Looks";
import { JobHead, StandsAt } from "./JobHead";
import styles from "./JobView.module.css";
import { Limits } from "./limits/Limits";
import { Verbs } from "./limits/Verbs";
import type { About, ProofValue } from "./proof";
import { Proof, useProof } from "./proof";
import { asItWas } from "./rounds/asItWas";
import { EarlierActs } from "./rounds/Earlier";
import { nothingChosen } from "./rounds/Rounds";
import { SourceReader } from "./why/SourceReader";
import { chosenIn } from "./why/Why";

const route = getRouteApi("/shell/jobs/$id");

export function JobView() {
  const { id } = route.useParams();
  return (
    <LoadedJob id={id} reading="Reading the job">
      {(job) => <Job key={job.id} job={job} />}
    </LoadedJob>
  );
}

function Job({ job: newest }: { job: JobDetail }) {
  useTitle(newest.title);
  const search = route.useSearch();
  const wanted = newest.rounds.find((round) => round.number === search.round && round.number < newest.round && round.closed_at)?.number;
  const opened = useRound(newest.id, wanted);
  const earlier = (wanted !== undefined && opened.data) || null;
  const job = useMemo(() => (earlier ? asItWas(newest, earlier) : newest), [newest, earlier]);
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

  const mayChange = !me || me.role === "owner" || (me.role !== "viewer" && me.name === job.requested_by);
  const isOver = hasEnded(newest);
  const mayAct = mayChange && earlier === null;
  const ended = isOver || earlier !== null;
  const value = useMemo<ProofValue>(
    () => ({ job, earlier, now: { mayAct: mayChange, ended: isOver }, search, go, open, mayAct, ended, about, instruct }),
    [job, earlier, mayChange, isOver, search, go, open, mayAct, ended, about, instruct],
  );

  // The job of now in its place would be taken for that round, and could be changed by a quick hand.
  if (wanted !== undefined && !earlier) {
    return (
      <Page>
        <PageHead title={job.title} />
        <Loaded query={opened} reading={`Reading round ${wanted}`}>
          {() => null}
        </Loaded>
        {opened.error && <TextButton onClick={() => go({ ...nothingChosen, round: undefined })}>Back to now</TextButton>}
      </Page>
    );
  }
  if (job.mode === "direct" && ended && !earlier && job.deliverables.some((each) => each.current_version > 0)) {
    return (
      <Proof value={value}>
        <DecidingProvider>
          <DirectAnswer asked={asked} />
        </DecidingProvider>
        <SourceReader />
      </Proof>
    );
  }
  return (
    <Proof value={value}>
      <DecidingProvider>
      <div className={styles.view} data-covered={covered || undefined}>
        <JobHead />
        {isPhone && (!ended || earlier) && (
          <div ref={controls} className={styles.controls}>
            <div className={styles.standsAt}>
              <StandsAt />
            </div>
            {!ended && <Verbs />}
            <EarlierActs />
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
      </DecidingProvider>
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
  const { digest, open: asks, hasList } = useDeciding();
  const { looks } = useBeside();
  const beside = useBesideName();
  const lines = useLines();
  const [first] = digest.look_at.flatMap(({ act_by: by }) => by ?? []).toSorted();
  const isChosen = chosenIn(job, search) !== null;
  // What a page that runs says stands there too.
  const hasPage = job.deliverables.some(({ media_type: type }) => type === "text/html" || type === "application/zip");
  // While something is open, the step that moves the work on stands above it.
  const counted = lines.filter(({ state }) => state !== "none");
  const isOpen = ended && (asks.length > 0 || hasList);
  return (
    <PanelBar
      label="Beside the sheet"
      open={search.panel ?? null}
      onOpen={(panel) => open(panel ?? undefined)}
      items={[
        { id: "brief", label: "Asked for", note: counted.length === 0 ? undefined : ended ? `${counted.filter(({ state }) => state === "met").length} of ${counted.length} met` : count(lines.length + unreadOf(job).length, "line") },
        ...(!isChosen && !beside && !hasPage ? [] : [{ id: "evidence" as const, label: isChosen ? "Why" : beside || "Why", note: isChosen || !ended || looks === 0 ? undefined : first ? `by ${day(first, first)}` : count(looks, "thing") }]),
        { id: "limits", label: ended ? "Details" : formatMoney(job.round > 1 ? job.spend.round_usd : job.spend.spent_usd), note: ended ? undefined : "spent" },
        ...(mayAct ? [{ id: "instruct" as const, label: "Tell Dobby", ink: !isOpen }] : []),
      ]}
    />
  );
}
