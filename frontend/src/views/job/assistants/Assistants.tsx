import type { Strand } from "@/api/contract";
import { useStopAssistant } from "@/api/rounds";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { useLive } from "@/events/live";
import { useProof } from "../proof";
import styles from "./Assistants.module.css";
import { assistantsOf, isAtWork } from "./atWork";

/** Who else works on this, with the two things a person can do about one of them. */
export function Assistants() {
  const { job } = useProof();
  const all = assistantsOf(job);
  const working = all.filter(isAtWork);
  // Once all have reported, what they found is in the work.
  if (working.length === 0) return null;
  const reported = all.filter((each) => !isAtWork(each));
  return (
    <section className={styles.assistants} aria-label="Assistants">
      <h3>Assistants</h3>
      <ul>
        {working.map((each) => (
          <One key={each.id} assistant={each} />
        ))}
      </ul>
      {reported.length > 0 && (
        <details>
          <summary>{`${reported.length} ${reported.length === 1 ? "has" : "have"} ended`}</summary>
          <ul>
            {reported.map(({ id, title, result }) => (
              <li key={id}>
                <h4>{title}</h4>
                <p>{result || "It left no report."}</p>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/** What it has to find out. The lead goes on to tell it how, and that is not for the person. */
const askedFor = (assignment: string): string => /^.*?[.?!](?=\s|$)/s.exec(assignment)?.[0] ?? assignment;

function One({ assistant: { id, title, assignment, activity, status } }: { assistant: Strand }) {
  const { job, mayAct, instruct } = useProof();
  const stop = useStopAssistant(job.id);
  const said = useLive(job.id).findLast((event) => event.kind === "activity" && event.data["strand_id"] === id)?.data["activity"];
  return (
    <li>
      <h4>{title}</h4>
      <p>{askedFor(assignment)}</p>
      <p className="quiet">{status === "waiting" ? "Waits for its turn" : typeof said === "string" ? said : activity}</p>
      {mayAct && (
        <p className={styles.verbs}>
          <TextButton aria-label={`Correct ${title}`} onClick={() => instruct({ strandId: id })}>
            Correct
          </TextButton>
          <TextButton aria-label={`Stop ${title}`} disabled={stop.isPending} onClick={() => stop.mutate(id)}>
            Stop
          </TextButton>
        </p>
      )}
      {stop.error && <Problem error={stop.error} />}
    </li>
  );
}
