import { getRouteApi, Link, useNavigate } from "@tanstack/react-router";
import type { JobCard, JobStatus } from "@/api/contract";
import { useJobs } from "@/api/jobs";
import { useSession } from "@/api/session";
import { useStanding } from "@/api/standing";
import type { ArchiveSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { BlankChoice } from "@/components/Blank";
import { Button } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead } from "@/components/Page";
import styles from "./ArchiveView.module.css";
import { byMonth, runsTogether } from "./months";
import { PastJob, PastRuns } from "./PastJob";
import { SearchLine } from "./SearchLine";

const route = getRouteApi("/shell/archive");

const ENDED: readonly JobStatus[] = ["complete", "partial", "blocked", "cancelled"];

const OUTCOMES: readonly { value: JobStatus | "any"; label: string }[] = [
  { value: "any", label: "however it ended" },
  { value: "complete", label: "that ended complete" },
  { value: "partial", label: "that ended with gaps" },
  { value: "blocked", label: "that were blocked" },
  { value: "cancelled", label: "that were stopped" },
];

/** Every job that has ended, to find one again. The address holds the search, so it can be kept or shared. */
export function ArchiveView() {
  useTitle("Past jobs");
  const search = route.useSearch();
  const navigate = useNavigate();
  const { q = "", status, standing } = search;
  const jobs = useJobs({ q, status: status ?? ENDED, standing });
  const change = (next: ArchiveSearch) => void navigate({ to: "/archive", search: next, replace: true });
  const narrowed = q !== "" || status !== undefined || standing !== undefined;

  return (
    <Page>
      <PageHead title="Past jobs" />
      <SearchLine key={standing} value={q} onChange={(words) => change({ ...rest(search, "q"), ...(words && { q: words }) })} />
      <p className={styles.filter}>
        Every job{" "}
        <BlankChoice
          label="Outcome"
          value={OUTCOMES.some(({ value }) => value === status) ? (status ?? "any") : "any"}
          set={status !== undefined}
          options={OUTCOMES}
          onChange={(outcome) => change({ ...rest(search, "status"), ...(outcome !== "any" && { status: outcome }) })}
        />
        {standing !== undefined && (
          <>
            , of the standing work <StandingName id={standing} />
          </>
        )}
        .{" "}
        {narrowed && (
          <Link to="/archive" search={{}} replace>
            Show all
          </Link>
        )}
      </p>
      <Loaded query={jobs} reading="Reading past jobs">
        {({ pages }) => {
          const found = pages.flat();
          if (found.length === 0) return <Nothing narrowed={narrowed} words={q} />;
          return <Found jobs={found} search={search} more={jobs.hasNextPage} />;
        }}
      </Loaded>
      {jobs.hasNextPage && (
        <p className={styles.more}>
          <Button busy={jobs.isFetchingNextPage} onClick={() => void jobs.fetchNextPage()}>
            Show earlier jobs
          </Button>
        </p>
      )}
    </Page>
  );
}

function rest(search: ArchiveSearch, without: keyof ArchiveSearch): ArchiveSearch {
  const { [without]: _, ...others } = search;
  return others;
}

function StandingName({ id }: { id: string }) {
  const work = useStanding().data?.find((each) => each.id === id);
  return (
    <Link to="/standing" search={{ work: id }}>
      {work?.title ?? "that is no longer here"}
    </Link>
  );
}

function Nothing({ narrowed, words }: { narrowed: boolean; words: string }) {
  if (words) return <p className={styles.nothing}>{`No past job mentions “${words}” here. The search looks at titles, requests and conclusions.`}</p>;
  return <p className={styles.nothing}>{narrowed ? "No past job is like this." : "No job has ended yet. Each one stays here when it does."}</p>;
}

function Found({ jobs, search, more }: { jobs: readonly JobCard[]; search: ArchiveSearch; more: boolean }) {
  const me = useSession().data?.person ?? null;
  const months = byMonth(jobs);
  return months.map(({ month, jobs: those }, index) => (
    <section key={month} className={styles.month} aria-label={month}>
      <h2>{month}</h2>
      <ul>
        {(search.standing === undefined ? runsTogether(those) : those.map((job): [JobCard] => [job])).map((entry) =>
          entry.length === 1 ? (
            <PastJob key={entry[0].id} job={entry[0]} me={me} />
          ) : (
            // The earliest month on the page may go on in what has not been asked for yet.
            <PastRuns key={entry[0].id} runs={entry} search={search} counted={!more || index < months.length - 1} />
          ),
        )}
      </ul>
    </section>
  ));
}
