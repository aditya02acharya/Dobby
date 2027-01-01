import type { ReactNode } from "react";
import type { LedgerEntry } from "@/api/commands";
import { useLedger, useSendCommand } from "@/api/commands";
import type { CommandKind, JobDetail } from "@/api/contract";
import { useChangeCommand } from "@/api/rounds";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import { When } from "@/components/When";
import { commandWords, list } from "@/lib/words";
import { useProof } from "../proof";
import styles from "./Instruct.module.css";
import { isInstruction, unreadOf, wordsOf } from "./standing";

/** What says something about the work. Whether a job is paused stands at its head. */
const SAYS: ReadonlySet<CommandKind> = new Set(["steer", "revise", "finish"]);

/**
 * What somebody told the job and the list above does not show: what is on its way, what did not
 * arrive, and what Dobby read without changing a line. "Received" is a promise, so only the server makes it.
 */
export function Ledger() {
  const { job } = useProof();
  const entries = useLedger(job.id, job.commands).toReversed();
  const underWay = entries.filter(({ state }) => state === "sending" || state === "not_sent");
  const isLine = (id: string) => job.brief.clauses.some((clause) => clause.command_id === id || clause.changed_by.some((change) => change.command_id === id));
  const read = entries.filter(({ id, state, stored }) => state === "applied" && stored?.standing === "in_force" && SAYS.has(stored.kind) && !isLine(id));
  return (
    <div className={styles.ledger}>
      <div role="status">
        {underWay.length > 0 && (
          <ul>
            {underWay.map((entry) => (
              <Entry key={entry.id} entry={entry} />
            ))}
          </ul>
        )}
        {unreadOf(job).length > 0 && <span className="visually-hidden">Received</span>}
      </div>
      {read.length > 0 && (
        <details>
          <summary>{read.length === 1 ? "One more thing was said" : `${read.length} more things were said`}</summary>
          <ul>
            {read.map((entry) => (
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
  const words = (stored ? wordsOf(stored) : command.text) || commandWords[command.kind];
  const added = job.materials.filter(({ letter }) => entry.materials.includes(letter)).map(({ letter, path }) => `${letter}, ${path}`);
  return (
    <li>
      <p className={styles.told}>
        {words}
        {about(command, job)}
      </p>
      {added.length > 0 && <p>{`With ${list(added)}`}</p>}
      <p className={styles.became}>
        {becameWords(entry)}{" "}
        {state === "not_sent" && <TextButton onClick={() => send.mutate(command)}>Send it again</TextButton>}
        {mayAct && stored && isInstruction(stored) && (
          <TextButton aria-label={`Take it back: ${words}`} disabled={change.isPending} onClick={() => change.mutate({ commandId: stored.id, withdrawn: true })}>
            Take it back
          </TextButton>
        )}
      </p>
      {change.error && <Problem error={change.error} />}
    </li>
  );
}

/** What an instruction is about, after its words. */
export function about({ places, clause_id: clause, strand_id: strand, passage }: LedgerEntry["command"], job: Pick<JobDetail, "brief" | "strands">): ReactNode {
  const line = job.brief.clauses.find((each) => each.id === clause);
  const assistant = job.strands.find((each) => each.id === strand);
  return (
    <>
      {places?.map(({ words, path }) => ` (${words || path})`)}
      {line && ` (line ${line.number})`}
      {assistant && ` (only to ${assistant.title})`}
      {passage && (
        <>
          {" "}
          <q>{shortened(passage)}</q>
        </>
      )}
    </>
  );
}

function becameWords({ state, at, appliedAt, problem, stored }: LedgerEntry): ReactNode {
  if (state === "sending") return "Sending";
  if (state === "not_sent") return `Not sent. ${problem ?? ""}`;
  // One that was meant for an assistant is told by what that assistant did with it.
  if (stored?.handed_back.length) return `${list(stored.handed_back)} had already reported. Dobby has it.`;
  if (stored?.strand_id) return stored.read_by.length > 0 ? `Read by ${list(stored.read_by.map(({ name }) => name))}` : "Not read yet";
  return (
    <>
      Dobby read it, <When at={appliedAt ?? new Date(at).toISOString()} />
    </>
  );
}

const shortened = (words: string) => (words.length > 90 ? `${words.slice(0, 88).trimEnd()}…` : words);
