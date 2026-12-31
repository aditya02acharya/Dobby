import { Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import type { JobDetail } from "@/api/contract";
import { useWhy } from "@/api/why";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Proofs } from "../job/why/Proofs";
import { OpenRef, Rows } from "../job/why/Why";
import { useProof } from "../job/proof";
import styles from "./Course.module.css";
import { Entries } from "./Entries";
import type { Reading } from "./inputs";
import type { Pressing } from "./Press";
import type { Finding, Stage } from "./stages";
import type { Moment } from "./story";

/** The record of what was pressed, under the stage it belongs to, with the way to the version as it was. */
export function Band({ job, stage, moments, at, choose }: Pressing & { job: JobDetail; stage: Stage; moments: readonly Moment[]; at: number }) {
  const [listed, setListed] = useState(false);
  const band = useRef<HTMLElement>(null);
  // An address or the list at the end of the page can lead to one that is out of sight.
  useEffect(() => {
    band.current?.scrollIntoView({ block: "nearest" });
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- another entry is another place to look at
  }, [at]);
  const why = useWhy(job.id, `e${at}`);
  const moment = moments.find(({ seq }) => seq === at);
  const here = moments.filter(({ seq }) => seq >= stage.from && seq <= stage.to);
  const openRef = why.data?.open_ref ?? "";
  if (!moment) return null;
  // Whatever was pressed belongs to what its stage made. A version leads to itself alone.
  const versions = stage.made.filter((each) => each.kind === "version").filter((each) => moment.version === null || each.seq === at);
  const reading = stage.inputs.find((each) => each.kind === "read");
  // The line for all who read begins with the same entry as the first of them.
  const isWhole = reading?.seq === at;
  const reader = isWhole ? undefined : reading?.readers.find((each) => each.seq === at);
  const finding = stage.findings.find(({ seq }) => seq === at);
  return (
    <section ref={band} className={styles.band} aria-label="Why it is so">
      {finding ? (
        <WhatFailed finding={finding} job={job} />
      ) : isWhole ? (
        <WhoRead reading={reading} job={job} />
      ) : (
        <>
          <h2>
            <bdi dir="auto">{reader?.title || moment.title}</bdi>
          </h2>
          {!reader && moment.detail && !why.data?.rests_on.some(({ text }) => text === moment.detail) && <p>{moment.detail}</p>}
          {reader ? <SourcesOf sources={reader.sources} job={job} /> : <Loaded query={why} reading="Reading the record">{(record) => <Rows why={record} assumed={moment.guess} />}</Loaded>}
        </>
      )}
      <div className={styles.acts}>
        {versions.map(({ deliverable, number }) => (
          <Link key={deliverable} to="/jobs/$id" params={{ id: job.id }} search={{ deliverable, version: number }}>
            {`Open version ${number}`}
            {versions.length > 1 && (
              <>
                {" of "}
                <bdi>{job.deliverables.find((each) => each.id === deliverable)?.title}</bdi>
              </>
            )}
          </Link>
        ))}
        {!finding && !moment.version && openRef !== `e${at}` && <OpenRef to={openRef} />}
        <TextButton aria-expanded={listed} onClick={() => setListed(!listed)}>
          {listed ? "Close the entries" : `All ${here.length} entries of this step`}
        </TextButton>
        <TextButton
          onClick={(event) => {
            // Whoever works by keyboard goes on where they were.
            const drawing = event.currentTarget.closest("li");
            (drawing?.querySelector<HTMLElement>(`.${styles.press}[aria-expanded="true"]`) ?? drawing?.querySelector("button"))?.focus();
            choose(undefined);
          }}
        >
          Close
        </TextButton>
      </div>
      {listed && <Entries moments={here} at={at} choose={choose} />}
    </section>
  );
}

/** All that the check said then. Its proof is kept only for the last time it was made. */
function WhatFailed({ finding: { check: id, text, passedAt }, job }: { finding: Finding; job: JobDetail }) {
  const check = job.checks.find((each) => each.id === id);
  const isLast = passedAt === null && check?.status === "failed" && check.summary === text;
  return (
    <>
      <h2>{check ? `The check “${check.name}” failed` : "A check failed"}</h2>
      {isLast && check.proofs.length > 0 ? <Proofs check={check} /> : <p dir="auto">{text}</p>}
    </>
  );
}

/** Everything that was read, under those who read it. */
function WhoRead({ reading: { sources, readers }, job }: { reading: Reading; job: JobDetail }) {
  const given = new Set(readers.flatMap((each) => each.sources));
  const rest = sources.filter((each) => !given.has(each));
  return (
    <>
      <h2>What was read</h2>
      <ul className={styles.sources}>
        {readers.map((reader) =>
          reader.title || reader.sources.length > 0 ? (
            <li key={reader.seq}>
              <b>
                <bdi>{reader.title || "Dobby itself"}</bdi>
              </b>
              {reader.gaveUp && ": gave up"}
              <SourcesOf sources={reader.sources} job={job} />
            </li>
          ) : null,
        )}
        {rest.length > 0 && (
          <li>
            <SourcesOf sources={rest} job={job} />
          </li>
        )}
      </ul>
    </>
  );
}

function SourcesOf({ sources, job }: { sources: readonly string[]; job: JobDetail }) {
  const { go } = useProof();
  return (
    <ul>
      {sources.map((id) => (
        <li key={id}>
          <TextButton onClick={() => go({ source: id })}>
            <bdi>{job.sources.find((each) => each.id === id)?.title}</bdi>
          </TextButton>
        </li>
      ))}
    </ul>
  );
}
