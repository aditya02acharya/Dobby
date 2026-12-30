import { Navigate } from "@tanstack/react-router";
import { useState } from "react";
import type { Desk, Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useSession } from "@/api/session";
import { useTitle } from "@/app/title";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead } from "@/components/Page";
import { useIsPhone } from "@/lib/useMediaQuery";
import { JobSheet } from "@/views/new-job/JobSheet";
import styles from "./DeskView.module.css";
import { Finished } from "./Finished";
import { daySpend, headline } from "./headline";
import { Needs } from "./needs/Needs";
import { UnderWay } from "./UnderWay";

/** What needs the person, a blank sheet for the next job, what is under way and what has ended. */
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
  const mayStart = me?.role !== "viewer";
  // What stands above as a decision is not listed again below.
  const waiting = new Set(desk.attention.map((item) => item.job_id));
  const underWay = desk.running.filter((job) => !waiting.has(job.id));
  // With nothing to decide, the blank sheet is the most useful thing on the desk, and the largest.
  // Settled when the desk is opened: news must not move the sheet while somebody writes on it.
  const [opened] = useState({ calm: desk.attention.length === 0, empty: desk.running.length + desk.finished.length === 0 });
  const calm = opened.calm && mayStart;
  const alone = calm && opened.empty;
  const spent = daySpend(desk);
  const sheet = mayStart && <JobSheet me={me} layout={alone ? "page" : "docket"} size={calm ? "large" : "usual"} typical={desk.typical} />;
  const isPhone = useIsPhone();
  const head = (
    <>
      <PageHead title={headline(desk)}>{spent && <p>{spent}</p>}</PageHead>
      <Needs items={desk.attention} jobs={desk.running} />
    </>
  );
  const rows = <UnderWay jobs={underWay} stoppedSince={desk.stopped_since} />;
  const ended = <Finished desk={desk} />;
  // One column has the sheet between the decisions and the lists. Two columns are read one after the other.
  if (isPhone || alone) {
    return (
      <div className={styles.desk}>
        {head}
        {sheet}
        {rows}
        {ended}
      </div>
    );
  }
  return (
    <div className={styles.desk} data-columns>
      <div className={styles.column}>
        {head}
        {calm && sheet}
        {rows}
      </div>
      <div className={styles.column}>
        {!calm && sheet}
        {ended}
      </div>
    </div>
  );
}
