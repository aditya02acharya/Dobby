import { useState } from "react";
import type { Person, StandingWork, StandingWrite } from "@/api/contract";
import { useGateways, useModels, useSettings } from "@/api/setup";
import { useSaveStanding } from "@/api/standing";
import { BriefLines } from "@/components/BriefLines";
import { Button, TextButton } from "@/components/Button";
import { TextField } from "@/components/Field";
import { PlanSentence, planProblem } from "@/components/plan/PlanSentence";
import { Problem, Said } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import type { Line } from "@/lib/brief";
import { countWritten, linesOf, requestOf } from "@/lib/brief";
import { writeOf } from "@/lib/standing";
import { LimitTerms, ModelTerms } from "@/views/new-job/Terms";
import { Answers } from "./Answers";
import { Hook } from "./Hook";
import { Runs } from "./Runs";
import { WorkActions } from "./WorkActions";
import styles from "./WorkSheet.module.css";

interface Edits {
  work: StandingWrite;
  lines: Line[];
}

const editsOf = (work: StandingWork): Edits => ({ work: writeOf(work), lines: linesOf(work.request) });

export interface WorkSheetProps {
  work: StandingWork;
  people: readonly Person[];
  me: Person | null;
}

/** One piece of standing work. It is edited in place, and nothing changes until it is saved. */
export function WorkSheet({ work, people, me }: WorkSheetProps) {
  const [edits, setEdits] = useState<Edits | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const save = useSaveStanding();
  const settings = useSettings().data;
  const models = useModels().data;
  const gateways = useGateways().data;
  const mayChange = me?.role !== "viewer";
  const now = edits ?? editsOf(work);
  const { trigger } = now.work;

  const change = (next: Partial<StandingWrite>) => {
    save.reset();
    setProblem(null);
    setEdits({ ...now, work: { ...now.work, ...next } });
  };

  const submit = () => {
    const wrong = countWritten(now.lines) === 0 ? "Write what it should do." : now.work.title.trim() === "" ? "Give it a name." : planProblem({ trigger }, Date.now());
    setProblem(wrong);
    if (wrong) return;
    save.mutate({ id: work.id, work: { ...now.work, title: now.work.title.trim(), request: requestOf(now.lines) } }, { onSuccess: () => setEdits(null) });
  };

  return (
    <article className={styles.column} aria-label={work.title}>
      <Sheet className={styles.sheet}>
        <header className={styles.head}>
          <h2>{work.title}</h2>
          {!work.active && <p>{`It is off. ${work.end_reason}`}</p>}
        </header>
        <fieldset disabled={!mayChange} className={styles.terms}>
          <legend className="visually-hidden">What it does, and when</legend>
          <BriefLines of="the request" lines={now.lines} onChange={(lines) => { save.reset(); setEdits({ ...now, lines }); }} disabled={!mayChange} />
          <section className={styles.term}>
            <h3>When it runs</h3>
            <PlanSentence
              value={{
                trigger,
                notify: now.work.notify ?? "on_change",
                recipients: now.work.recipients ?? [],
                run_if_missed: now.work.run_if_missed ?? true,
                ends_at: now.work.ends_at ?? null,
                max_runs: now.work.max_runs ?? null,
              }}
              onChange={change}
              people={people}
              me={me}
              {...(work.trigger.hook_path && { hook: <Hook path={work.trigger.hook_path} /> })}
            />
          </section>
          {settings && models && gateways && (
            <section className={styles.term}>
              <h3>Limits for each run</h3>
              <ModelTerms
                settings={settings}
                models={models}
                gateways={gateways}
                limits={now.work.limits ?? {}}
                model={now.work.model ?? null}
                onModel={(model) => change({ model })}
              />
              <LimitTerms settings={settings} value={now.work.limits ?? {}} onChange={(limits) => change({ limits })} repeats={trigger.kind !== "once"} />
            </section>
          )}
          {edits && <TextField label="Name in your lists" value={now.work.title} onChange={(event) => change({ title: event.target.value })} />}
        </fieldset>
        <Answers work={work} mayChange={mayChange} />
        {(problem !== null || save.error) && <Problem error={save.error ?? new Error(problem ?? "")} />}
        {save.isSuccess && !edits && <Said>Saved. The next run uses it.</Said>}
        {edits && (
          <div className={styles.save}>
            <Button look="ink" busy={save.isPending} onClick={submit}>
              Save these changes
            </Button>
            <TextButton onClick={() => { setEdits(null); setProblem(null); save.reset(); }}>Put it back as it was</TextButton>
          </div>
        )}
      </Sheet>
      {mayChange && <WorkActions work={work} />}
      <Runs work={work} />
    </article>
  );
}
