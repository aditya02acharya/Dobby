import type { ReactNode } from "react";
import type { LedgerEntry } from "@/api/commands";
import { useLedger } from "@/api/commands";
import { useSendCommand } from "@/api/commands";
import { TextButton } from "@/components/Button";
import { When } from "@/components/When";
import { commandWords, list } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";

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
  const added = job.materials.filter(({ letter }) => entry.materials.includes(letter)).map(({ letter, path }) => `${letter}, ${path}`);
  return (
    <li>
      <p className={styles.told}>
        {command.text || commandWords[command.kind]}
        {command.places?.map(({ words, path }) => ` (${words || path})`)}
        {line && ` (line ${line.number})`}
        {command.passage && (
          <>
            {" "}
            <q>{shortened(command.passage)}</q>
          </>
        )}
      </p>
      {added.length > 0 && <p>{`With ${list(added)}`}</p>}
      <p className={styles.became}>
        {becameWords(entry)}{" "}
        {state === "not_sent" && <TextButton onClick={() => send.mutate(command)}>Send it again</TextButton>}
      </p>
    </li>
  );
}

function becameWords({ state, at, appliedAt, problem, command }: LedgerEntry): ReactNode {
  switch (state) {
    case "sending":
      return "Sending";
    case "not_sent":
      return `Not sent. ${problem ?? ""}`;
    case "received":
      return (
        <>
          {command.timing === "now" ? "Received, " : "Received, for after this step, "}
          <When at={new Date(at).toISOString()} />
        </>
      );
    case "applied":
      return (
        <>
          Taken into account, <When at={appliedAt ?? new Date(at).toISOString()} />
        </>
      );
    case "superseded":
      return "Overtaken by a later instruction";
    case "withdrawn":
      return "Withdrawn";
  }
}

const shortened = (words: string) => (words.length > 90 ? `${words.slice(0, 88).trimEnd()}…` : words);
