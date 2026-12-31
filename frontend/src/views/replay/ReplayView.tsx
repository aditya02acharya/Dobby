import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { useMemo, useState } from "react";
import type { JobDetail, TraceEvent } from "@/api/contract";
import { useTrace } from "@/api/jobs";
import { useModels } from "@/api/setup";
import type { JobSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { LoadedJob } from "@/components/LoadedJob";
import { Stamp } from "@/components/Stamp";
import type { ProofValue } from "../job/proof";
import { Proof } from "../job/proof";
import { Course } from "./Course";
import { Entries } from "./Entries";
import { isPlain } from "./fold";
import { Plain } from "./Plain";
import styles from "./ReplayView.module.css";
import { roundsOf } from "./stages";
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

/** How the result became what it is, and behind it the whole record. */
function Story({ job, events }: { job: JobDetail; events: readonly TraceEvent[] }) {
  useTitle(`How it went: ${job.title}`);
  const { at } = route.useSearch();
  const navigate = route.useNavigate();
  const models = useModels().data;
  const [listed, setListed] = useState(false);
  const rounds = useMemo(() => roundsOf(events, job), [events, job]);
  const plain = isPlain(rounds);
  const moments = useMemo(() => storyOf(events, job, models), [events, job, models]);
  const choose = (seq: number | undefined) => void navigate({ search: { at: seq }, replace: true, resetScroll: false });

  return (
    <div className={styles.page}>
      <header>
        <Link to="/jobs/$id" params={{ id: job.id }}>
          <bdi>{job.title}</bdi>
        </Link>
        <div>
          <h1>How it went</h1>
          {!plain && <Stamp job={job} />}
        </div>
      </header>
      {plain ? <Plain job={job} round={rounds[0]!} /> : <Course job={job} rounds={rounds} moments={moments} at={at} choose={choose} />}
      {job.outcome?.said && (
        // Its own account, which nobody held against the work.
        <section aria-label="What Dobby says">
          <h2>What Dobby says</h2>
          <p dir="auto" className="pencil">
            {job.outcome.said}
          </p>
        </section>
      )}
      <footer>
        <TextButton aria-expanded={listed} onClick={() => setListed(!listed)}>
          {listed ? "Close the record" : "The whole record, entry by entry"}
        </TextButton>
        {listed && <Entries moments={moments} at={at} choose={choose} />}
      </footer>
    </div>
  );
}
