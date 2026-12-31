import type { Check, DeliverableVersion, JobDetail } from "@/api/contract";
import type { SpotLook } from "@/components/ManuscriptSpots";
import { searchable } from "@/lib/findWords";
import type { TextSpot } from "@/lib/manuscript/marks";
import { isInstruction, readsLater } from "../brief/standing";

interface Noted {
  spots: TextSpot[];
  looks: Map<string, SpotLook>;
}

/** What a reviewer quoted: under "Where", or in the name of the proof. Code has found it in the work before the check could fail. */
const quotesOf = ({ proofs }: Check): string[] => proofs.flatMap(({ label, content }) => (label === "Where" ? content : (/^“(.+)”$/s.exec(label)?.[1] ?? [])));

/** While the job works: the words that a check found wrong. What is wrong with them stands beside their line, so here is only which one it is. */
export function faultsIn({ brief, checks }: Pick<JobDetail, "brief" | "checks">, file: string, text: string): Noted {
  const spots: TextSpot[] = [];
  const looks = new Map<string, SpotLook>();
  const find = searchable(text);
  for (const check of checks) {
    if (check.status !== "failed" || !check.required || check.accepted_in !== null || (check.deliverable_id ?? file) !== file) continue;
    const places = quotesOf(check).flatMap((words) => find(words) ?? []);
    const line = brief.clauses.find(({ id }) => id === check.clause_id);
    const key = `fault-${check.id}`;
    spots.push(...places.map(({ from, to }) => ({ key, start: from, end: to })));
    looks.set(key, { wrong: true, note: line ? `Line ${line.number} is not met.` : "Not right yet.", by: "check" });
  }
  return { spots, looks };
}

/**
 * What was said about words that still stand in this version, from before it was said. Two times are
 * compared and nothing is judged: whether the next version follows it is for the checks.
 */
export function saidAbout(job: Pick<JobDetail, "commands" | "status">, file: string, version: Pick<DeliverableVersion, "created_at">, text: string): Noted {
  const spots: TextSpot[] = [];
  const looks = new Map<string, SpotLook>();
  const late = job.commands.filter((command) => isInstruction(command) && command.passage !== "" && command.at > version.created_at && (command.deliverable_id ?? file) === file);
  if (late.length === 0) return { spots, looks };
  const find = searchable(text);
  for (const { id, passage, text: said, status } of late) {
    const places = passage.split(/\n+/).flatMap((line) => find(line) ?? []);
    if (places.length === 0) continue;
    const key = `said-${id}`;
    spots.push(...places.map(({ from, to }) => ({ key, start: from, end: to })));
    looks.set(key, { lit: true, note: said, became: `${status === "received" ? readsLater(job) : "Dobby has read it."} This text is from before.`, by: "person" });
  }
  return { spots, looks };
}
