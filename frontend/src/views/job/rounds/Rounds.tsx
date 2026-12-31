import type { Round } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { When } from "@/components/When";
import { formatMoney } from "@/lib/money";
import { jobStatusWords } from "@/lib/words";
import styles from "../brief/Brief.module.css";
import { useProof } from "../proof";

/** More of them are folded, because a long job is mostly read at its end. */
const IN_VIEW = 5;

/** The earlier rounds of a job, one line each. An opened one shows everything as it was. */
export function Rounds() {
  const { job } = useProof();
  const earlier = job.rounds.filter((round) => round.number < job.round && round.closed_at).toReversed();
  if (earlier.length === 0) return null;
  const rest = earlier.slice(IN_VIEW);
  return (
    <section className={styles.part} aria-label="Earlier rounds">
      <h3>Earlier rounds</h3>
      <ul className={styles.rounds}>{earlier.slice(0, IN_VIEW).map(line)}</ul>
      {rest.length > 0 && (
        <details>
          <summary>{`${rest.length} before that`}</summary>
          <ul className={styles.rounds}>{rest.map(line)}</ul>
        </details>
      )}
    </section>
  );
}

const line = (round: Round) => <Line key={round.number} round={round} />;

/** "Round 1, 28 February. Complete, $1.20." */
function Line({ round: { number, closed_at: closed, outcome, status, spent_usd: spent } }: { round: Round }) {
  const { go } = useProof();
  const came = status === "set_aside" ? "Stopped, and nothing of it kept" : outcome ? jobStatusWords[outcome.status] : "Stopped";
  return (
    <li>
      {`Round ${number}, `}
      {closed && <When at={closed} as="day" />}
      {`. ${came}, ${formatMoney(spent)}. `}
      <TextButton aria-label={`Open round ${number} as it was`} onClick={() => go({ ...nothingChosen, round: number })}>
        Open
      </TextButton>
    </li>
  );
}

/** What was selected in one round means nothing in another. */
export const nothingChosen = {
  deliverable: undefined,
  version: undefined,
  compare: undefined,
  clause: undefined,
  claim: undefined,
  check: undefined,
  why: undefined,
  source: undefined,
  page: undefined,
  view: undefined,
  file: undefined,
  panel: undefined,
};
