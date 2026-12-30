import { Link } from "@tanstack/react-router";
import type { LearningReport } from "@/api/contract";
import { useLearningReport } from "@/api/learning";
import { useModels } from "@/api/setup";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { modelName } from "@/lib/models";
import { formatMoney } from "@/lib/money";
import { count, duration } from "@/lib/time";
import { Intervals } from "./Intervals";
import styles from "./Record.module.css";
import { openingWords, workRows } from "./rates";

export function TrackRecord() {
  const report = useLearningReport();
  return (
    <Loaded query={report} reading="Counting how jobs went">
      {(all) => <Read report={all} />}
    </Loaded>
  );
}

function Read({ report }: { report: LearningReport }) {
  const models = useModels().data ?? [];
  if (report.checked_jobs === 0) {
    return (
      <>
        <p className={styles.opening}>{openingWords(report)}</p>
        <WhereToJudge />
      </>
    );
  }
  const effort = effortWords(report);
  const rows = workRows(report.verified_completion, (ref) => modelName(ref, models));
  return (
    <>
      <p className={styles.opening}>{openingWords(report)}</p>
      <div className={styles.sections}>
        {rows.length > 0 && (
          <Section title="Complete and right">
            <p className={`quiet ${styles.sentences}`}>
              Only a person’s judgement counts here, never what Dobby says of its own work. The line is where the true rate probably lies. What has fewer than 20 judged jobs is left out.
            </p>
            <Intervals rows={rows} />
          </Section>
        )}
        <Section title="Where it went wrong">
          <div className={styles.sentences}>
            <p>{wrongWords(report.confident_errors, "called complete, and a person found that it was not right")}</p>
            <p>{wrongWords(report.needless_refusals, "given up as impossible, and a person found that it was not")}</p>
          </div>
        </Section>
        {effort.length > 0 && (
          <Section title="What it takes">
            <div className={styles.sentences}>
              {effort.map((each) => (
                <p key={each}>{each}</p>
              ))}
            </div>
          </Section>
        )}
        <Section title="How far to trust this">
          <div className={styles.sentences}>
            {report.notes.map((note) => (
              <p key={note}>{note}</p>
            ))}
            <WhereToJudge />
          </div>
        </Section>
      </div>
    </>
  );
}

const WhereToJudge = () => (
  <p>
    A job is judged at the end of its own page. Those that have ended are under <Link to="/archive">Past jobs</Link>.
  </p>
);

const wrongWords = (jobs: number, what: string): string => (jobs === 0 ? `No job was ${what}.` : `${count(jobs, "job")} ${jobs === 1 ? "was" : "were"} ${what}.`);

function effortWords(report: LearningReport): string[] {
  const { cost_per_verified_usd: cost, median_minutes: minutes, interruptions_per_job: stops, approval_rate: approved } = report;
  return [
    cost !== null && `Each job that was right cost ${formatMoney(cost)}, with the cost of those that were not shared among them.`,
    minutes !== null && `Half of the complete jobs took ${minutes < 1 ? "less than a minute" : `less than ${duration(minutes * 60)}`} of work.`,
    stops !== null && (stops === 0 ? "Dobby has not stopped to ask anybody yet." : `Dobby stopped to ask ${stops === 1 ? "once" : `${stops} times`} in a job on average.`),
    approved !== null && `People approved ${Math.round(approved * 100)}% of what it asked to do.`,
  ].filter((each) => each !== false);
}
