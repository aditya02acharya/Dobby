import type { ReactNode } from "react";
import type { LedgerEntry } from "@/api/commands";
import { useLedger } from "@/api/commands";
import { useSendCommand } from "@/api/commands";
import type { CommandKind } from "@/api/contract";
import { useChangeCommand } from "@/api/rounds";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import { commandWords, list } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";

/** What binds the work until somebody takes it back. */
const INSTRUCTIONS: ReadonlySet<CommandKind> = new Set(["steer", "revise"]);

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
  const { job, mayAct } = useProof();
  const change = useChangeCommand(job.id);
  const send = useSendCommand(job.id);
  const { command, state, stored } = entry;
  const line = job.brief.clauses.find((clause) => clause.id === command.clause_id);
  const assistant = job.strands.find((strand) => strand.id === command.strand_id);
  const canWithdraw = mayAct && stored !== null && stored.standing === "in_force" && (state === "applied" || state === "received") && INSTRUCTIONS.has(stored.kind);
  const added = job.materials.filter(({ letter }) => entry.materials.includes(letter)).map(({ letter, path }) => `${letter}, ${path}`);
  return (
    <li>
      <p className={styles.told}>
        {command.text || commandWords[command.kind]}
        {command.places?.map(({ words, path }) => ` (${words || path})`)}
        {line && ` (line ${line.number})`}
        {assistant && ` (only to ${assistant.title})`}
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
        {canWithdraw && (
          <TextButton aria-label={`Withdraw: ${command.text}`} disabled={change.isPending} onClick={() => change.mutate({ commandId: stored.id, withdrawn: true })}>
            Withdraw
          </TextButton>
        )}
      </p>
      {change.error && <Problem error={change.error} />}
    </li>
  );
}

function becameWords({ state, at, appliedAt, problem, command, stored }: LedgerEntry): ReactNode {
  if (stored?.standing === "covered") return "The brief says this now.";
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
      // One that was meant for an assistant is told by what that assistant did with it.
      if (stored?.handed_back.length) return `${list(stored.handed_back)} had already reported. Dobby has it.`;
      if (stored?.strand_id && stored.read_by.length > 0) return `Read by ${list(stored.read_by.map(({ name }) => name))}`;
      if (stored?.strand_id) return "Not read yet";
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
