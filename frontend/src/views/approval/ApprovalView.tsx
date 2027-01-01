import { getRouteApi, Link } from "@tanstack/react-router";
import { useMemo, useRef, useState } from "react";
import type { Action, JobDetail } from "@/api/contract";
import { useDecideAction, useResolveAction } from "@/api/jobs";
import { useSession } from "@/api/session";
import type { ApprovalPanel, ApprovalSearch } from "@/app/search";
import { useTitle } from "@/app/title";
import { ButtonLink } from "@/components/Button";
import { LoadedJob } from "@/components/LoadedJob";
import { Page, PageHead } from "@/components/Page";
import { Panel, PanelBar } from "@/components/Panel";
import { Tabs } from "@/components/Tabs";
import { count, pastAfterVerb } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { askWords, jobStatusWords } from "@/lib/words";
import styles from "./Approval.module.css";
import { compareActions } from "./compare";
import { attachedFiles, readContent } from "./content";
import { Decision } from "./Decision";
import { effectOf } from "./effect";
import { AsChanged, AsSent } from "./Letter";
import { stageOf, who } from "./stage";
import { Terms } from "./Terms";
import { Changes, Why } from "./Why";

const route = getRouteApi("/shell/jobs/$id/approve/$actionId");

/** One effect outside Dobby, to decide on or to look back at. */
export function ApprovalView() {
  const { id, actionId } = route.useParams();
  return (
    <LoadedJob id={id} reading="Reading what Dobby wants to do">
      {(detail) => {
        const action = detail.actions.find((each) => each.id === actionId);
        return action ? <Approval key={action.id} job={detail} action={action} /> : <Missing job={detail} />;
      }}
    </LoadedJob>
  );
}

function Missing({ job }: { job: JobDetail }) {
  useTitle("Nothing to decide");
  return (
    <Page>
      <PageHead title="There is no such request">
        <p>It may have belonged to a job that was deleted.</p>
      </PageHead>
      <ButtonLink to="/jobs/$id" params={{ id: job.id }}>
        Go to the job
      </ButtonLink>
    </Page>
  );
}

function Approval({ job, action }: { job: JobDetail; action: Action }) {
  const search = route.useSearch();
  const navigate = route.useNavigate();
  const change = (next: ApprovalSearch) => void navigate({ search: (old) => ({ ...old, ...next }), replace: true });
  const now = useNow();
  const person = useSession().data?.person ?? null;
  const decide = useDecideAction(job.id);
  const resolve = useResolveAction(job.id);
  const bench = useRef<HTMLDivElement>(null);

  const [wasOpen] = useState(action.status === "proposed");
  const overtaken = wasOpen && action.status !== "proposed" && !decide.isSuccess;

  const replaced = job.actions.find((each) => each.id === action.replaces_id);
  const successor = job.actions.find((each) => each.replaces_id === action.id);
  const effect = effectOf(action);
  const stage = stageOf(action, { effect, me: person?.name, now, successor, job });
  const content = useMemo(() => readContent(action), [action]);
  const files = attachedFiles(job.id, action);
  const comparison = useMemo(() => compareActions(action, replaced), [action, replaced]);
  const { changes } = comparison;
  // Whether something arrived is a question of fact. Its terms and its reasons were settled before.
  const settling = stage.asks === "settling";

  const view = changes.length === 0 ? "sent" : (search.view ?? (stage.asks === "decision" ? "changes" : "sent"));
  const title = stage.asks === "decision" ? askWords(action) : action.title;
  useTitle(title);

  const show = (number: number) => {
    change({ view: "changes", panel: undefined });
    requestAnimationFrame(() => {
      const place = bench.current?.querySelector<HTMLElement>(`[data-change="${number}"]`);
      place?.scrollIntoView({ block: "center" });
      place?.focus({ preventScroll: true });
    });
  };
  const panel = (id: ApprovalPanel) => ({ open: search.panel === id, onClose: () => change({ panel: undefined }) });
  const since = sinceWords(replaced, person?.name, now);

  const sheet = view === "sent" ? <AsSent content={content} files={files} crop={stage.crop} /> : <AsChanged content={content} files={files} comparison={comparison} />;

  return (
    <div className={styles.view} data-asks={stage.asks}>
      <header className={styles.head}>
        <div>
          <h1>{title}</h1>
          <p className="quiet">
            For {job.requested_by === person?.name ? "your job" : `${job.requested_by}'s job`}{" "}
            <Link to="/jobs/$id" params={{ id: job.id }}>
              {job.title}
            </Link>
            , {jobWords(job, stage.asks !== "nothing")}
          </p>
        </div>
        {stage.now && <p className={styles.now}>{stage.now}</p>}
      </header>

      <div className={styles.columns}>
        {!settling && (
          <Panel title={stage.termsHeading} className={styles.terms} {...panel("terms")}>
            <Terms action={action} content={content} effect={effect} open={stage.asks === "decision"} now={now} />
          </Panel>
        )}

        <div className={styles.middle}>
          {changes.length > 0 ? (
            <Tabs
              label="How to show the content"
              current={view}
              onChange={(next) => change({ view: next })}
              tabs={[
                { id: "changes", label: since.tab },
                { id: "sent", label: stage.sentTab },
              ]}
            >
              {(bar, tabPanel) => (
                <>
                  <div className={styles.bar}>{bar}</div>
                  <div ref={bench} className={styles.bench}>
                    {tabPanel(sheet)}
                  </div>
                </>
              )}
            </Tabs>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, and may hold nothing else to focus
            <div ref={bench} className={styles.bench} role="region" aria-label={stage.asks === "decision" ? "What would leave" : stage.sentTab} tabIndex={0}>
              {sheet}
            </div>
          )}
        </div>

        {!settling && (
          <Panel title={changes.length > 0 ? "Changes and reasons" : "Reasons"} quietTitle className={styles.why} {...panel("changes")}>
            {changes.length > 0 && <Changes title={since.title} since={since.more} changes={changes} onShow={show} />}
            <Why action={action} job={job} stage={stage} />
          </Panel>
        )}
      </div>

      <Panel title={stage.asks === "nothing" ? "What became of it" : "Decide"} quietTitle className={styles.strip} {...panel("decide")}>
        <Decision
          job={job}
          action={action}
          content={content}
          stage={stage}
          effect={effect}
          person={person}
          changes={changes.length}
          now={now}
          successor={successor}
          overtaken={overtaken}
          decide={decide}
          resolve={resolve}
          onApproved={() => change({ view: "sent" })}
        />
      </Panel>

      <PanelBar
        label="Parts of this decision"
        open={search.panel ?? null}
        onOpen={(id) => change({ panel: id ?? undefined })}
        items={[
          ...(settling
            ? []
            : [
                { id: "terms" as const, label: "Terms" },
                changes.length > 0
                  ? { id: "changes" as const, label: count(changes.length, "change"), note: "and reasons" }
                  : { id: "changes" as const, label: "Reasons" },
              ]),
          stage.asks === "nothing" ? { id: "decide", label: "Result" } : { id: "decide", label: settling ? effect.question : "Decide", ink: true },
        ]}
      />
    </div>
  );
}

function jobWords(job: JobDetail, asking: boolean): string {
  if (job.status === "waiting") return asking && job.needs === 1 ? "which is waiting for this and nothing else." : "which is waiting for you.";
  if (job.status === "running" || job.status === "queued") return "which goes on.";
  return `which is ${jobStatusWords[job.status].toLowerCase()}.`;
}

/** What the changes are measured from: an approval that ended, a refusal, or a version nobody decided on. */
function sinceWords(replaced: Action | undefined, me: string | undefined, now: number) {
  if (!replaced?.decided_by || !replaced.decided_at) {
    const more = replaced ? `The version before was proposed ${pastAfterVerb(replaced.proposed_at, now)}.` : "";
    return { tab: "Changes since the last version", title: "Changed since the last version", more };
  }
  const name = who(replaced.decided_by, me);
  const person = name === "You" ? "you" : name;
  const refused = replaced.status === "denied";
  const verb = refused ? "refused" : "approved";
  return {
    tab: `Changes since ${person} ${verb} it`,
    title: `Changed since ${person} ${verb} it`,
    more: `${name} ${verb} an earlier version ${pastAfterVerb(replaced.decided_at, now)}.${refused ? "" : " That approval does not cover this one."}`,
  };
}
