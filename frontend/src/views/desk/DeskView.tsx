import { Navigate } from "@tanstack/react-router";
import type { Desk, Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useSession } from "@/api/session";
import { useTitle } from "@/app/title";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead, Section } from "@/components/Page";
import { fullMoment } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useNow } from "@/lib/useNow";
import { JobSheet } from "@/views/new-job/JobSheet";
import { Changed, Finished } from "./Changed";
import styles from "./DeskView.module.css";
import { daySpend, headline } from "./headline";
import { Needs } from "./needs/Needs";
import { StandingTable } from "./StandingTable";
import { Stringline } from "./Stringline";

const FEW_NEEDS = 2;

/** What needs the person, a blank sheet for the next job, what changed, what runs and what recurs. */
export function DeskView() {
  useTitle("Desk");
  const person = useSession().data?.person ?? null;
  return (
    <Page wide>
      <Loaded query={useDesk()} reading="Reading your desk">
        {(desk) => (desk.ready ? <OnTheDesk desk={desk} me={person} /> : <Navigate to="/start" replace />)}
      </Loaded>
    </Page>
  );
}

function OnTheDesk({ desk, me }: { desk: Desk; me: Person | null }) {
  const now = useNow();
  const mayStart = me?.role !== "viewer";
  // With nothing to decide, the blank sheet is the most useful thing on the desk, and the largest.
  const calm = desk.attention.length === 0 && mayStart;
  // Beside a short column of decisions the news would leave a hole, so it goes under them. On a phone the sheet comes first.
  const isPhone = useIsPhone();
  const newsUnderNeeds = !calm && !isPhone && desk.attention.length <= FEW_NEEDS;
  const hasNews = desk.changes.length > 0 || desk.finished.length > 0 || desk.notices.some((each) => !each.read);
  const alone = calm && !hasNews;
  const sheet = mayStart && <JobSheet me={me} layout={alone ? "page" : "docket"} size={calm ? "large" : "usual"} typical={desk.typical} />;
  return (
    <div className={styles.desk} data-alone={alone || undefined}>
      <div className={styles.first}>
        <PageHead title={headline(desk)}>
          <p>{`${fullMoment(now)}. ${daySpend(desk)}`}</p>
        </PageHead>
        <Needs items={desk.attention} jobs={desk.running} />
        {calm && sheet}
        {newsUnderNeeds && <Changed desk={desk} />}
      </div>
      <div className={styles.second}>
        {!calm && sheet}
        {!newsUnderNeeds && <Changed desk={desk} />}
      </div>
      {desk.running.length > 0 && (
        <Section title="Under way" className={styles.across}>
          <Stringline jobs={desk.running} changes={desk.changes} />
        </Section>
      )}
      <Finished desk={desk} className={styles.across} />
      {desk.standing.length > 0 && (
        <Section title="Standing work" className={styles.across}>
          <StandingTable work={desk.standing} me={me} />
        </Section>
      )}
    </div>
  );
}
