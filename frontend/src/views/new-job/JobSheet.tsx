import { Link, useNavigate } from "@tanstack/react-router";
import type { FormEvent } from "react";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { afterwards } from "@/api/afterwards";
import type { Person, TypicalCost } from "@/api/contract";
import { useDeleteFile } from "@/api/files";
import { useCreateJob } from "@/api/jobs";
import { useGateways, useModels, usePeople, useSettings } from "@/api/setup";
import { useSaveStanding } from "@/api/standing";
import { useUploads } from "@/api/uploads";
import { useNewJobKeyChoice } from "@/app/shortcut";
import { BriefLines } from "@/components/BriefLines";
import { Button, TextButton } from "@/components/Button";
import { Field } from "@/components/Field";
import { PlanSentence, planProblem } from "@/components/plan/PlanSentence";
import { Problem } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { countWritten } from "@/lib/brief";
import { formatMoney } from "@/lib/money";
import type { Plan } from "@/lib/standing";
import { firstPlan } from "@/lib/standing";
import { count } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { Attachments } from "./Attachments";
import { changeDraft, claimDraft, clearDraft, currentDraft, jobFrom, standingFrom, titleFrom, useDraft } from "./draft";
import styles from "./JobSheet.module.css";
import { LimitTerms, ModelTerms, othersOf, PeopleTerms } from "./Terms";
import { useFileDrop } from "./useFileDrop";

export interface JobSheetProps {
  me: Person | null;
  /** `docket` keeps everything on the sheet. `page` puts the terms in the margin beside it. */
  layout: "docket" | "page";
  size?: "usual" | "large";
  typical: TypicalCost | null;
  /** False where the page itself is called "New job". */
  titled?: boolean;
}

const PROMPTS = ["What should exist when this is done?", "Anything it must do, or must avoid?"] as const;

/** A blank brief: one requirement to a line, and under it the terms on which it is done. */
export function JobSheet({ me, layout, size = "usual", typical, titled = true }: JobSheetProps) {
  // Once for each person, and before the draft is read for the first time.
  useState(() => claimDraft(me?.id ?? ""));
  const navigate = useNavigate();
  const draft = useDraft();
  const { lines, files, plan } = draft;
  const settings = useSettings().data;
  const models = useModels().data;
  const gateways = useGateways().data;
  const people = usePeople().data ?? [];
  const create = useCreateJob();
  const schedule = useSaveStanding();
  const forget = useDeleteFile();
  const newJobKey = useNewJobKeyChoice();
  const form = useRef<HTMLFormElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const uploads = useUploads((file) => changeDraft((now) => ({ files: [...now.files, file] })));
  const drop = useFileDrop(uploads.add);
  const busy = create.isPending || schedule.isPending;
  const written = countWritten(lines);
  // On a phone the margin would lie below the button that starts the job.
  const termsInside = useIsPhone() || layout === "docket";

  const start = (event?: FormEvent) => {
    event?.preventDefault();
    if (busy) return;
    // A blank keeps what was typed when the caret leaves it, which has to happen before sending.
    if (document.activeElement instanceof HTMLInputElement) {
      const field = document.activeElement;
      flushSync(() => field.blur());
    }
    const unfinished = form.current?.querySelector<HTMLElement>("[aria-invalid]");
    const now = currentDraft();
    const wrong = obstacle(now, uploads.waiting);
    setProblem(unfinished ? null : wrong);
    if (unfinished) return unfinished.focus();
    if (countWritten(now.lines) === 0) form.current?.querySelector("textarea")?.focus();
    if (wrong) return;
    if (now.plan) {
      afterwards(schedule.mutateAsync({ work: standingFrom(now, now.plan) }), ({ id }) => {
        clearDraft();
        void navigate({ to: "/standing", search: { work: id } });
      });
    } else {
      afterwards(create.mutateAsync(jobFrom(now)), ({ id }) => {
        clearDraft();
        void navigate({ to: "/jobs/$id", params: { id } });
      });
    }
  };

  // Under the sheet's own title, or straight under the page's.
  const Heading = titled ? "h3" : "h2";
  const terms = settings && models && gateways && (
    <>
      <section className={styles.term}>
        <Heading>{plan ? "Who does it" : "Who does it, and who checks"}</Heading>
        <ModelTerms
          settings={settings}
          models={models}
          gateways={gateways}
          limits={draft.limits}
          model={draft.model}
          onModel={(model) => changeDraft({ model })}
          {...(!plan && { reviewModel: draft.reviewModel, onReviewModel: (reviewModel: string | null) => changeDraft({ reviewModel }) })}
        />
      </section>
      <section className={styles.term}>
        <Heading>{plan && plan.trigger.kind !== "once" ? "Limits for each run" : "Limits for this job"}</Heading>
        <LimitTerms
          settings={settings}
          value={draft.limits}
          onChange={(limits) => changeDraft({ limits })}
          repeats={plan !== null && plan.trigger.kind !== "once"}
        />
      </section>
      {layout === "page" && !plan && othersOf(people, me).length > 0 && (
        <section className={styles.term}>
          <Heading>Who may see it</Heading>
          <PeopleTerms people={people} me={me} viewers={draft.viewers} approvers={draft.approvers} onChange={changeDraft} />
        </section>
      )}
    </>
  );

  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-element-interactions -- Ctrl and Enter start it from any field
    <form
      ref={form}
      className={styles.form}
      data-layout={layout}
      aria-label="New job"
      noValidate
      onSubmit={start}
      onKeyDown={(event) => {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) start(event);
      }}
    >
      <Sheet className={styles.sheet} data-over={drop.over || undefined} data-size={size} {...drop.handlers}>
        {titled && (
          <div className={styles.head}>
            <h2>New job</h2>
            {newJobKey && (
              <span className="quiet small wide-only">
                <kbd>N</kbd> to start writing
              </span>
            )}
          </div>
        )}
        <BriefLines lines={lines} onChange={(next) => changeDraft({ lines: next })} prompts={PROMPTS} size={size} forNewJob onFiles={uploads.add} />
        <p className={styles.count} aria-live="polite">
          {written > 1
            ? `${count(written, "requirement")}. Each one is checked before the job can be called complete.`
            : "A question gets a direct answer. For anything larger, put one requirement on each line."}
        </p>
        <Attachments
          files={files}
          uploads={uploads.uploads}
          onAdd={uploads.add}
          onRemove={(id) => {
            changeDraft((now) => ({ files: now.files.filter((each) => each.id !== id) }));
            forget.mutate(id);
          }}
          onRetry={uploads.retry}
          onDrop={uploads.drop}
        />
        {termsInside && terms}
        {plan && <PlanTerms heading={Heading} plan={plan} people={people} me={me} title={titleFrom(lines)} />}
        {(problem !== null || create.error || schedule.error) && <Problem error={create.error ?? schedule.error ?? new Error(problem ?? "")} />}
        <div className={styles.start}>
          <Button type="submit" look="ink" busy={busy} className={styles.go}>
            {plan ? (plan.trigger.kind === "once" ? "Schedule this job" : "Set up this work") : "Start"}
          </Button>
          <span className="quiet small wide-only">
            <kbd>Ctrl</kbd> <kbd>Enter</kbd>
          </span>
          <span className={styles.later}>
            {plan ? (
              <TextButton onClick={() => changeDraft({ plan: null })}>Start it now instead</TextButton>
            ) : layout === "docket" ? (
              <Link to="/new" search={{ repeat: true }}>
                Start later, or repeat
              </Link>
            ) : (
              <TextButton onClick={() => changeDraft({ plan: firstPlan(settings?.timezone ?? "UTC") })}>Start later, or repeat</TextButton>
            )}
          </span>
        </div>
        {typical && <p className="quiet small">{typicalWords(typical)}</p>}
        <p className={styles.drop} aria-hidden="true">
          Drop to add
        </p>
      </Sheet>
      {!termsInside && <div className={styles.margin}>{terms}</div>}
    </form>
  );
}

function PlanTerms({ heading: Heading, plan, people, me, title }: { heading: "h2" | "h3"; plan: Plan; people: readonly Person[]; me: Person | null; title: string }) {
  const change = (next: Partial<Plan>) => changeDraft((now) => ({ plan: { ...(now.plan ?? plan), ...next } }));
  return (
    <section className={styles.term} aria-label="When it runs">
      <Heading>When it runs</Heading>
      <PlanSentence value={plan} onChange={change} people={people} me={me} />
      <Field label="Name in your lists">
        {(control) => <input {...control} value={plan.title} placeholder={title} onChange={(event) => change({ title: event.target.value })} />}
      </Field>
    </section>
  );
}

/** Half of the jobs cost less than the first figure, nine in ten less than the last. */
function typicalWords({ median_usd: median, high_usd: high }: TypicalCost): string {
  return `Jobs here usually cost about ${formatMoney(median)}. Few cost over ${formatMoney(high)}.`;
}

function obstacle({ lines, files, plan }: ReturnType<typeof currentDraft>, waiting: number): string | null {
  if (countWritten(lines) === 0) return "Write what you want first.";
  if (waiting > 0) return `${count(waiting, "file is", "files are")} still on the way. Start again in a moment.`;
  if (!plan) return null;
  if (files.length > 0) return "Files cannot go with work that starts later yet. Remove them, or start it now.";
  return planProblem(plan, Date.now());
}
