import { getRouteApi, Link } from "@tanstack/react-router";
import type { Person, StandingWork } from "@/api/contract";
import { useSession } from "@/api/session";
import { usePeople } from "@/api/setup";
import { useStanding } from "@/api/standing";
import { useTitle } from "@/app/title";
import { ButtonLink } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead } from "@/components/Page";
import { useIsPhone } from "@/lib/useMediaQuery";
import { numberWord } from "@/lib/words";
import styles from "./StandingView.module.css";
import { Timetable } from "./Timetable";
import { WorkSheet } from "./WorkSheet";

const route = getRouteApi("/shell/standing");

/** Work that starts by itself: a timetable, and beside it the one that is open. */
export function StandingView() {
  useTitle("Standing work");
  const me = useSession().data?.person ?? null;
  return (
    <Page wide>
      <Loaded query={useStanding()} reading="Reading what runs by itself">
        {(works) => (works.length > 0 ? <Works works={works} me={me} /> : <NothingYet mayStart={me?.role !== "viewer"} />)}
      </Loaded>
    </Page>
  );
}

function NothingYet({ mayStart }: { mayStart: boolean }) {
  return (
    <>
      <PageHead title="Nothing runs by itself yet">
        <p className={styles.lead}>
          Dobby can do a job again every Monday, once at a later time, when a page on the web changes, or when another program
          calls. Each run has its own limits, and tells you only what you ask to hear.
        </p>
      </PageHead>
      {mayStart && (
        <ButtonLink to="/new" search={{ repeat: true }}>
          Write the first one
        </ButtonLink>
      )}
    </>
  );
}

function headline(works: readonly StandingWork[]): string {
  const active = works.filter((each) => each.active).length;
  if (active === 0) return "Nothing runs by itself now";
  return `${numberWord(active)} ${active === 1 ? "job runs" : "jobs run"} by ${active === 1 ? "itself" : "themselves"}`;
}

function Works({ works, me }: { works: readonly StandingWork[]; me: Person | null }) {
  const { work: id } = route.useSearch();
  const people = usePeople().data ?? [];
  const isPhone = useIsPhone();
  const open = works.find((each) => each.id === id);
  const mayStart = me?.role !== "viewer";
  const sheet = open && <WorkSheet key={open.id} work={open} people={people} me={me} />;

  if (isPhone && open) {
    return (
      <>
        <h1 className="visually-hidden">Standing work</h1>
        <p className={styles.back}>
          <Link to="/standing">All standing work</Link>
        </p>
        {sheet}
      </>
    );
  }
  return (
    <>
      <PageHead title={headline(works)}>
        {mayStart && (
          <ButtonLink size="lesser" to="/new" search={{ repeat: true }}>
            Add another
          </ButtonLink>
        )}
      </PageHead>
      <div className={styles.columns} data-open={open !== undefined || undefined}>
        <Timetable works={works} open={open?.id} people={people} me={me} />
        {open ? sheet : id !== undefined && <p>This work is no longer here.</p>}
      </div>
    </>
  );
}
