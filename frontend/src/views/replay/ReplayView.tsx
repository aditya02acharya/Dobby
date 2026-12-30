import { getRouteApi, Link } from "@tanstack/react-router";
import { useEffect, useMemo, useState } from "react";
import type { JobDetail, TraceEvent } from "@/api/contract";
import { useTrace } from "@/api/jobs";
import { useModels } from "@/api/setup";
import { useTitle } from "@/app/title";
import { Tick } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { LoadedJob } from "@/components/LoadedJob";
import { clock, past } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { useIsPhone } from "@/lib/useMediaQuery";
import { Known } from "./Known";
import { Moments } from "./Moments";
import styles from "./ReplayView.module.css";
import { Scrubber } from "./Scrubber";
import { momentOf, standingAt } from "./story";
import { WorkThen } from "./WorkThen";

const route = getRouteApi("/shell/jobs/$id/replay");

export function ReplayView() {
  const { id } = route.useParams();
  const trace = useTrace(id);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = trace;
  useEffect(() => {
    if (hasNextPage && !isFetchingNextPage) void fetchNextPage();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);
  const events = useMemo(() => trace.data?.pages.flat() ?? [], [trace.data]);
  return (
    <LoadedJob id={id} reading="Reading the job">
      {(detail) => (
        <Loaded query={trace} reading="Reading what happened">
          {() => (events.length === 0 ? <p className={styles.empty}>Nothing has happened yet.</p> : <Replay job={detail} events={events} />)}
        </Loaded>
      )}
    </LoadedJob>
  );
}

/** The whole job again, one event at a time: what it knew, what it had spent and what the work looked like. */
function Replay({ job, events }: { job: JobDetail; events: readonly TraceEvent[] }) {
  useTitle(`How ${job.title} went`);
  const { at } = route.useSearch();
  const navigate = route.useNavigate();
  const models = useModels().data;
  const now = useNow();
  const isPhone = useIsPhone();
  const [everything, setEverything] = useState(false);
  const all = useMemo(() => events.map((event) => momentOf(event, job, models)), [events, job, models]);
  // One that the address names stays in the list, even when it is a small one.
  const moments = useMemo(() => all.filter((moment) => everything || !moment.small || moment.seq === at), [all, everything, at]);
  const index = Math.max(0, moments.findLastIndex((moment) => moment.seq <= (at ?? 0)));
  const moment = moments[index]!;
  const standing = useMemo(() => standingAt(events, moment.seq), [events, moment.seq]);
  const go = (next: number) => {
    const target = moments[next];
    if (target) void navigate({ search: { at: target.seq }, replace: true, resetScroll: false });
  };

  return (
    <div className={styles.view}>
      <header className={styles.head}>
        <h1>How this job went</h1>
        <p>
          <Link to="/jobs/$id" params={{ id: job.id }}>
            {job.title}
          </Link>
        </p>
      </header>
      <div className={styles.body}>
        {!isPhone && (
          <section className={styles.list} aria-label="What happened">
            <Tick label="Every payment, step and call" checked={everything} onChange={(event) => setEverything(event.target.checked)} />
            <Moments moments={moments} current={index} onGo={go} />
          </section>
        )}
        <div className={styles.then}>
          <section className={styles.moment} aria-label="This moment" aria-live="polite">
            <p className="quiet">
              {[past(moment.at, now), standing.step > 0 && `step ${standing.step}`, moment.by].filter(Boolean).join(", ")}
            </p>
            <h2>{moment.title}</h2>
            {moment.detail && <p>{moment.detail}</p>}
          </section>
          <WorkThen job={job} standing={standing} />
        </div>
        <Known job={job} standing={standing} moment={events.find((event) => event.seq === moment.seq)!} />
      </div>
      <Scrubber
        moments={moments}
        current={index}
        words={`${clock(moment.at)}, ${moment.title}`}
        spent={standing.spentUsd}
        limit={job.spend.limit_usd}
        onGo={go}
      />
    </div>
  );
}
