import type { ReactNode } from "react";
import type { JobDetail, TraceEvent } from "@/api/contract";
import { PatchStrip } from "@/components/Patches";
import { clock } from "@/lib/time";
import styles from "./ReplayView.module.css";
import type { Standing } from "./story";

/** What the job had to go on at this point. What the event itself brought stands out. */
export function Known({ job, standing, moment }: { job: JobDetail; standing: Standing; moment: TraceEvent }) {
  const sources = standing.sources.flatMap((id) => job.sources.find((source) => source.id === id) ?? []).toReversed();
  const claims = standing.claims.flatMap((id) => job.claims.find((claim) => claim.id === id) ?? []).toReversed();
  const questions = standing.openQuestions.flatMap((id) => job.questions.find((question) => question.id === id) ?? []);
  const decisions = standing.decisions.toReversed();
  // In the order of the brief, as everywhere else.
  const checks = job.checks.flatMap(({ id }) => {
    const status = standing.checks.get(id);
    return status ? [{ status }] : [];
  });
  const isNew = (id: string) => Object.values(moment.data).includes(id) || undefined;
  return (
    // It scrolls by itself and holds nothing to focus, and a keyboard has to be able to scroll it.
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <section className={styles.known} aria-label="Known by then" tabIndex={0}>
      <Part title="Open questions" count={questions.length}>
        {questions.map((question) => (
          <li key={question.id} data-new={isNew(question.id)}>
            {question.text}
          </li>
        ))}
      </Part>
      <Part title="Settled" count={decisions.length}>
        {decisions.map(({ at, text }) => (
          <li key={`${at} ${text}`} data-new={at === moment.at || undefined}>
            <span className="quiet">{clock(at)}</span> {text}
          </li>
        ))}
      </Part>
      {checks.length > 0 && (
        <section>
          <h3>Checks</h3>
          <PatchStrip checks={checks} />
        </section>
      )}
      <Part title="Claims" count={claims.length}>
        {claims.map((claim) => (
          <li key={claim.id} data-new={isNew(claim.id)}>
            <b>{claim.number}</b> <span>{claim.text}</span>
          </li>
        ))}
      </Part>
      <Part title="Read" count={sources.length} empty="Nothing had been read yet.">
        {sources.map((source) => (
          <li key={source.id} data-new={isNew(source.id)}>
            {source.title}
          </li>
        ))}
      </Part>
    </section>
  );
}

function Part({ title, count, empty, children }: { title: string; count: number; empty?: string; children: ReactNode }) {
  if (count === 0 && !empty) return null;
  return (
    <section>
      <h3>
        {title} {count > 0 && <span className="quiet">{count}</span>}
      </h3>
      {count > 0 ? <ul>{children}</ul> : <p className="quiet">{empty}</p>}
    </section>
  );
}
