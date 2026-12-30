import type { LedgerEntry } from "@/api/commands";
import { useLedger } from "@/api/commands";
import type { CommandKind } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { TextButton } from "@/components/Button";
import { When } from "@/components/When";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";

const controlWords: Partial<Record<CommandKind, string>> = {
  pause: "Pause",
  resume: "Go on",
  finish: "Finish with what it has",
  cancel: "Stop",
};

/** What the person told the job, latest first. "Received" is a promise, so only the server makes it. */
export function Ledger() {
  const { job } = useProof();
  const entries = useLedger(job.id, job.commands).toReversed();
  const [latest, ...earlier] = entries;
  if (!latest) return null;
  return (
    <div className={styles.ledger}>
      <div role="status">
        <ul>
          <Entry entry={latest} />
        </ul>
      </div>
      {earlier.length > 0 && (
        <details>
          <summary>{earlier.length === 1 ? "One before that" : `${earlier.length} before that`}</summary>
          <ul>
            {earlier.map((entry) => (
              <Entry key={entry.id} entry={entry} />
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function Entry({ entry }: { entry: LedgerEntry }) {
  const { job } = useProof();
  const send = useSendCommand(job.id);
  const { command, state } = entry;
  const line = job.brief.clauses.find((clause) => clause.id === command.clause_id);
  return (
    <li>
      <p className={styles.told}>
        {command.text || controlWords[command.kind]}
        {line && ` (line ${line.number})`}
        {command.passage && (
          <>
            {" "}
            <q>{shortened(command.passage)}</q>
          </>
        )}
      </p>
      <p className={styles.became}>
        <When at={new Date(entry.at).toISOString()} />
        {`. ${becameWords(entry)}`}{" "}
        {state === "not_sent" && <TextButton onClick={() => send.mutate(command)}>Send it again</TextButton>}
      </p>
    </li>
  );
}

function becameWords({ state, appliedAtStep, problem, command }: LedgerEntry): string {
  switch (state) {
    case "sending":
      return "Sending";
    case "not_sent":
      return `Not sent. ${problem ?? ""}`;
    case "received":
      return command.timing === "now" ? "Received" : "Received, for after this step";
    case "applied":
      return appliedAtStep === null ? "Applied" : `Applied at step ${appliedAtStep}`;
    case "superseded":
      return "Overtaken by a later instruction";
  }
}

const shortened = (words: string) => (words.length > 90 ? `${words.slice(0, 88).trimEnd()}…` : words);
