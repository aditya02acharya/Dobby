import { getRouteApi, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import type { Material, Person } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useJob } from "@/api/jobs";
import { useSession } from "@/api/session";
import { useTitle } from "@/app/title";
import { Button } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead } from "@/components/Page";
import { handTo, keyOf } from "@/components/material/handing";
import { linesOf } from "@/lib/brief";
import { firstPlan } from "@/lib/standing";
import { changeDraft, claimDraft, clearDraft, currentDraft, isBlank, NEW_JOB, useDraft } from "./draft";
import { JobSheet } from "./JobSheet";
import styles from "./NewJobView.module.css";

const route = getRouteApi("/shell/new");

export function NewJobView() {
  useTitle("New job");
  const session = useSession();
  return (
    <Page>
      <div className={styles.page}>
      <Loaded query={session} reading="Opening a blank sheet">
        {({ person }) => (person?.role === "viewer" ? <OnlyLooking /> : <Writing me={person} />)}
      </Loaded>
      </div>
    </Page>
  );
}

function OnlyLooking() {
  return (
    <PageHead title="You can read jobs here, but not start them">
      <p>An owner can change that under Setup, People.</p>
    </PageHead>
  );
}

function Writing({ me }: { me: Person | null }) {
  useState(() => claimDraft(me?.id ?? ""));
  const { from, repeat } = route.useSearch();
  const navigate = useNavigate();
  const { plan } = useDraft();
  const typical = useDesk().data?.typical ?? null;

  // The address asks for a schedule once. After that the draft remembers it.
  useEffect(() => {
    if (!repeat) return;
    if (!currentDraft().plan) changeDraft({ plan: firstPlan() });
    void navigate({ to: "/new", search: from ? { from } : {}, replace: true });
  }, [repeat, from, navigate]);

  return (
    <>
      <PageHead title={plan ? "New job, for later" : "New job"} />
      {from !== undefined && <Earlier id={from} />}
      <JobSheet me={me} layout="page" size="large" typical={typical} titled={false} />
    </>
  );
}

/** What took the place of A is A to the request, which was written before. */
function firstLetter(materials: readonly Material[], letter: string): string {
  const before = materials.find((each) => each.replaced_by === letter);
  return before ? firstLetter(materials, before.letter) : letter;
}

/** Starts from an earlier job's request. What is already on the sheet is only replaced when the person says so. */
function Earlier({ id }: { id: string }) {
  const navigate = useNavigate();
  const { data: job } = useJob(id);
  const done = () => void navigate({ to: "/new", search: {}, replace: true });
  const use = () => {
    if (job) {
      clearDraft();
      changeDraft({ lines: linesOf(job.request) });
      for (const file of job.materials.filter(({ replaced_by: other }) => other === null)) {
        handTo(NEW_JOB).receive(file, { key: keyOf(firstLetter(job.materials, file.letter)), ...(file.use_origin === "chosen" && { use: file.use, quotable: file.quotable }), group: file.group });
      }
    }
    done();
  };
  const blank = isBlank(useDraft());
  useEffect(() => {
    if (job && blank) use();
  });
  if (!job || blank) return null;
  return (
    <div className={styles.earlier}>
      <p>
        You were already writing something. Replace it with the request of <strong>{job.title}</strong>?
      </p>
      <p className={styles.acts}>
        <Button onClick={use}>Replace what is on the sheet</Button>
        <Button onClick={done}>Keep what I wrote</Button>
      </p>
    </div>
  );
}
