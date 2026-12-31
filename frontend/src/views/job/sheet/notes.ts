import type { DeliverableVersion, JobDetail } from "@/api/contract";
import type { SpotLook } from "@/components/ManuscriptSpots";
import { searchable } from "@/lib/findWords";
import type { TextSpot } from "@/lib/manuscript/marks";
import { isInstruction, readsLater } from "../brief/standing";

/**
 * What was said about words that still stand in this version, from before it was said. Two times are
 * compared and nothing is judged: whether the next version follows it is for the checks.
 */
export function saidAbout(job: Pick<JobDetail, "commands" | "status">, file: string, version: Pick<DeliverableVersion, "created_at">, text: string): { spots: TextSpot[]; looks: Map<string, SpotLook> } {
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
