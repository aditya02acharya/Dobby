import type { Action, Check, Deliverable, JobDetail } from "@/api/contract";
import { list } from "@/lib/words";
import { isUntouched } from "@/views/job/headline";
import { effectOf } from "./effect";
import { capital } from "./stage";

/**
 * Dobby asks before it checks, so somebody may be about to send what nothing has judged as it is, what
 * failed, or what has a newer version. Empty when there is nothing of that.
 */
export function unseenWords(job: Pick<JobDetail, "checks" | "deliverables">, action: Action): string {
  const attached = job.deliverables.flatMap((file) => versionsIn(action, file).map((version) => ({ file, version })));
  // The checks are about the newest version, and say nothing about one before it.
  const older = attached.filter(({ file, version }) => version !== file.current_version);
  const newest = attached.filter((each) => !older.includes(each)).map(({ file }) => ({ file, checks: job.checks.filter((check) => check.deliverable_id === file.id) }));
  const unseen = newest.filter(({ checks }) => checks.length === 0 || checks.some(isOpen)).map(({ file }) => named(file));
  const failed = newest.filter(({ checks }) => checks.some(({ status, accepted_in: accepted }) => status === "failed" && accepted === null)).map(({ file }) => named(file));
  const before = isUntouched(job) && older.length === 0 ? "any check" : unseen.length > 0 ? `${list(unseen)} ${unseen.length === 1 ? "is" : "are"} checked` : "";
  return [
    before && `After your yes it is ${effectOf(action).done} as it stands, before ${before}.`,
    failed.length > 0 && `${list(failed)} failed a check.`,
    older.length > 0 && `${capital(list(older.map(({ file, version }) => `version ${version} of ${named(file)}`)))} ${older.length === 1 ? "is" : "are"} not the newest.`,
  ]
    .filter(Boolean)
    .join(" ");
}

const named = ({ title }: Deliverable) => `“${title}”`;

const isOpen = ({ status }: Check): boolean => status === "not_run" || status === "stale" || status === "running";

/** One file can be attached in two formats. */
function versionsIn({ payload }: Action, { id }: Deliverable): number[] {
  const attached: unknown = payload["attachments"];
  if (!Array.isArray(attached)) return [];
  const versions = attached.flatMap((each: { deliverable_id?: unknown; version?: unknown } | null) => (each?.deliverable_id === id && typeof each.version === "number" ? each.version : []));
  return [...new Set(versions)];
}
