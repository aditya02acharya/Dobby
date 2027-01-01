import type { Round } from "@/api/contract";
import { useJob } from "@/api/jobs";
import { Button, TextButton } from "@/components/Button";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { count } from "@/lib/time";
import briefStyles from "../brief/Brief.module.css";
import { putTogether } from "../brief/standing";
import { useProof } from "../proof";
import { nothingChosen } from "./Rounds";
import styles from "./Rounds.module.css";

/** Under the title, while an earlier round is looked at: which one it is. */
export function EarlierWords({ round: { number, closed_at: closed, spent_usd: spent } }: { round: Round }) {
  return (
    <p>
      <strong>{`Round ${number}`}</strong>, as it was {closed && <When at={closed} as="afterVerb" />}
      {`, for ${formatMoney(spent)}.`}
    </p>
  );
}

/** The two ways on from an earlier round, always in sight. */
export function EarlierActs() {
  const { go, now, instruct } = useProof();
  const { earlier } = useProof();
  if (!earlier) return null;
  return (
    <div className={styles.acts}>
      {now.mayAct && now.ended && (
        <Button
          onClick={() => {
            go({ ...nothingChosen, round: undefined });
            instruct({ fromRound: earlier.number });
          }}
        >
          Go back to this
        </Button>
      )}
      <Button look="ink" onClick={() => go({ ...nothingChosen, round: undefined })}>
        Back to now
      </Button>
    </div>
  );
}

/** What was asked for in it, above the lines that came of it. The first round is the request itself. */
export function AskedThen() {
  const { job, earlier } = useProof();
  // As it was then, the job has no instructions.
  const opener = useJob(job.id).data?.commands.find(({ id }) => id === earlier?.command_id);
  if (!earlier || earlier.number === 1 || !earlier.text) return null;
  return (
    <section className={briefStyles.asked} aria-label="What was asked for">
      {opener?.put_together ? <p>{putTogether(opener)}</p> : <p className="ink">{earlier.text}</p>}
    </section>
  );
}

/** Which passages of the file on the sheet this round wrote anew. */
export function ChangedThen({ deliverable }: { deliverable: string }) {
  const { earlier, go } = useProof();
  const change = earlier?.files.find((each) => each.deliverable_id === deliverable);
  if (!change || change.before === null || change.changed === 0) return null;
  const { before, changed, of, first } = change;
  return (
    <p className={styles.changed}>
      {`This round changed ${changed} of ${count(of, "paragraph")}: ${first.map((words) => `“${words.replace(/\.$/, "")}”`).join(", ")}${changed > first.length ? " and more" : ""}. `}
      <TextButton onClick={() => go({ compare: before })}>What changed</TextButton>
    </p>
  );
}
