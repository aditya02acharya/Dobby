import { useChangeCommand } from "@/api/rounds";
import { useModels } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { modelName } from "@/lib/models";
import { useProof } from "../proof";
import styles from "./Rounds.module.css";

/** Above this share the work itself runs short of room. */
const TOO_MUCH = 0.4;
const MOST = 5;

/** After many rounds what was said crowds out the work. These instructions take most of the room. */
export function SaidShare() {
  const { job } = useProof();
  const models = useModels().data;
  const change = useChangeCommand(job.id);
  if (job.said_share <= TOO_MUCH) return null;
  const longest = job.commands
    .filter((command) => command.standing === "in_force" && command.text)
    .toSorted((one, other) => other.text.length - one.text.length)
    .slice(0, MOST);
  return (
    <section className={styles.share} aria-label="What you have said">
      <p>
        {`What you have said takes ${Math.round(job.said_share * 100)}% of what ${modelName(job.model, models)} can read at once. `}
        Take back what no longer counts, let the brief cover it, or choose a model that reads more.
      </p>
      <ul>
        {longest.map(({ id, text, round }) => (
          <li key={id}>
            <p>{text}</p>
            <p className="quiet">{`Round ${round}`}</p>
            <p className={styles.verbs}>
              <TextButton aria-label={`Take it back: ${text}`} disabled={change.isPending} onClick={() => change.mutate({ commandId: id, withdrawn: true })}>
                Take it back
              </TextButton>
              <TextButton aria-label={`The brief covers this: ${text}`} disabled={change.isPending} onClick={() => change.mutate({ commandId: id, covered: true })}>
                The brief covers this
              </TextButton>
            </p>
          </li>
        ))}
      </ul>
      {change.error && <Problem error={change.error} />}
    </section>
  );
}
