import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import type { JobDetail, TraceEvent } from "@/api/contract";
import { useTrace } from "@/api/jobs";
import { useModels } from "@/api/setup";
import { useWhy } from "@/api/why";
import type { JobSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { Tick } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { LoadedJob } from "@/components/LoadedJob";
import { clock, day } from "@/lib/time";
import { useIsNarrow } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import type { ProofValue } from "../job/proof";
import { Proof } from "../job/proof";
import { OpenRef, Rows } from "../job/why/Why";
import styles from "./ReplayView.module.css";
import type { Moment } from "./story";
import { storyOf } from "./story";

const route = getRouteApi("/shell/jobs/$id/replay");
const nothing = () => undefined;

export function ReplayView() {
  const { id } = route.useParams();
  const trace = useTrace(id);
  return (
    <LoadedJob id={id} reading="Reading the job">
      {(detail) => (
        <Loaded query={trace} reading="Reading what happened">
          {(events) => (
            <InJob job={detail}>
              <Story job={detail} events={events} />
            </InJob>
          )}
        </Loaded>
      )}
    </LoadedJob>
  );
}

/** What is said here in the words of a job leads into it. */
function InJob({ job, children }: { job: JobDetail; children: ReactNode }) {
  const navigate = useNavigate();
  const value = useMemo<ProofValue>(
    () => ({
      job,
      search: {},
      go: (search: JobSearch) => void navigate({ to: "/jobs/$id", params: { id: job.id }, search }),
      open: nothing,
      earlier: null,
      now: { mayAct: false, ended: true },
      mayAct: false,
      ended: true,
      about: null,
      instruct: nothing,
    }),
    [job, navigate],
  );
  return <Proof value={value}>{children}</Proof>;
}

/** What the job turned on, in order, and why each of it was so. */
function Story({ job, events }: { job: JobDetail; events: readonly TraceEvent[] }) {
  useTitle(`How it went: ${job.title}`);
  const { at } = route.useSearch();
  const navigate = route.useNavigate();
  const models = useModels().data;
  const now = useNow();
  const isNarrow = useIsNarrow();
  const [everything, setEverything] = useState(false);
  const all = useMemo(() => storyOf(events, job, models), [events, job, models]);
  // One that the address names stays in the list, even when it is a small one.
  const moments = useMemo(() => all.filter((moment) => everything || moment.turning || moment.seq === at), [all, everything, at]);
  const chosen = moments.find((moment) => moment.seq === at);
  const choose = (seq: number) => void navigate({ search: { at: seq === at ? undefined : seq }, replace: true, resetScroll: false });
  const answer = chosen && <WhyThen key={chosen.seq} job={job} moment={chosen} />;

  return (
    <div className={styles.page}>
      <header>
        <Link to="/jobs/$id" params={{ id: job.id }}>
          {job.title}
        </Link>
        <h1>How it went</h1>
      </header>
      <div className={styles.body}>
        <div>
          <ol className={styles.moments} aria-label="What happened">
            {moments.map((moment, index) => {
              const date = day(moment.at, now);
              return (
                <li key={moment.seq}>
                  {/* The day is said where it is not today, and once for all that happened on it. */}
                  {date !== "" && date !== day(moments[index - 1]?.at ?? now, now) && <h2>{date}</h2>}
                  <button type="button" aria-pressed={moment === chosen} onClick={() => choose(moment.seq)}>
                    <time dateTime={moment.at}>{clock(moment.at)}</time>
                    <span className={moment.guess ? "pencil" : undefined}>{moment.title}</span>
                  </button>
                  {isNarrow && moment === chosen && answer}
                </li>
              );
            })}
          </ol>
          {moments.length === 0 && <p>Nothing has happened yet.</p>}
          <Tick label="Everything it read, wrote down, checked and paid" checked={everything} onChange={(event) => setEverything(event.target.checked)} />
        </div>
        {!isNarrow && <aside aria-label="Why">{answer}</aside>}
      </div>
    </div>
  );
}

function WhyThen({ job, moment }: { job: JobDetail; moment: Moment }) {
  const why = useWhy(job.id, `e${moment.seq}`);
  const openRef = why.data?.open_ref ?? "";
  return (
    <section className={styles.why} aria-label="Why it is so">
      <h2>{moment.title}</h2>
      {moment.detail && !why.data?.rests_on.some(({ text }) => text === moment.detail) && <p>{moment.detail}</p>}
      <Loaded query={why} reading="Reading the record">
        {(record) => <Rows why={record} assumed={moment.guess} />}
      </Loaded>
      {moment.version ? (
        <Link to="/jobs/$id" params={{ id: job.id }} search={{ deliverable: moment.version.deliverable, version: moment.version.number }}>
          Open this version
        </Link>
      ) : (
        openRef !== `e${moment.seq}` && <OpenRef to={openRef} />
      )}
    </section>
  );
}
