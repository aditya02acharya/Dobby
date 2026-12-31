import type { CheckStatus, Claim, JobDetail, Material, RoundDetail, Why } from "@/api/contract";
import { speaks } from "@/lib/speaks";
import type { Chosen } from "../why/Why";

/**
 * A job as it was when an earlier round ended, so that it is drawn like any other. What came later
 * is left out: files, versions, sources, material and actions.
 */
export function asItWas(job: JobDetail, round: RoundDetail): JobDetail {
  const ended = Date.parse(round.closed_at ?? round.opened_at);
  const wasThere = (at: string) => Date.parse(at) <= ended;
  const sources = job.sources.filter(({ number }) => round.sources.includes(number));
  const known = new Set(sources.map(({ id }) => id));
  return {
    ...job,
    status: round.outcome?.status ?? "cancelled",
    headline: round.outcome?.headline ?? "",
    activity: "",
    model: round.model,
    round: round.number,
    finished_at: round.closed_at,
    brief: round.brief,
    limits: { ...job.limits, ...round.limits },
    checks: round.checks,
    choices: round.choices,
    outcome: round.outcome,
    guesses: round.outcome?.guesses ?? [],
    sources,
    claims: job.claims.flatMap((claim) => claimThen(claim, known)),
    deliverables: job.deliverables.flatMap((file) => {
      const current = round.versions[file.id];
      if (!current) return [];
      return [{ ...file, current_version: current, versions: file.versions.filter(({ number }) => number <= current), stale_reason: "", locked: [] }];
    }),
    materials: job.materials.filter(({ added_at: added }) => wasThere(added)).map(notYetReplaced),
    questions: job.questions.filter(({ asked_at: asked }) => wasThere(asked)),
    actions: job.actions.filter(({ proposed_at: proposed }) => wasThere(proposed)),
    spend: { ...job.spend, spent_usd: round.spent_usd, round_usd: round.spent_usd },
    time: { ...job.time, working_seconds: round.working_seconds, round_working_seconds: round.working_seconds, waiting_seconds: 0 },
    conflicts: round.conflicts,
    commands: [],
    strands: [],
    stall: null,
    if_stopped_now: null,
    verdict: null,
    suggestion: null,
    needs: 0,
  };
}

const notYetReplaced = (item: Material): Material => ({ ...item, replaced_by: null });

/** One that rests on a source of later has no place in an earlier round. */
function claimThen(claim: Claim, known: ReadonlySet<string>): Claim[] {
  if (claim.evidence.length === 0) return [{ ...claim, deliverable_ids: [] }]; // shown only where the text cites it
  const evidence = claim.evidence.filter((passage) => known.has(passage.source_id));
  return evidence.length > 0 ? [{ ...claim, evidence }] : [];
}

const NEVER_MADE = "nobody checked this";
const becameOf: Record<CheckStatus, string> = {
  passed: "this held",
  failed: "this did not pass",
  waived: "this was accepted as it is",
  could_not_run: "this could not be checked",
  stale: NEVER_MADE,
  not_run: NEVER_MADE,
  running: NEVER_MADE,
};

/** The rows of *Why* from what the round kept. The record that the server reads for them is the one of now. */
export function whyThen(job: JobDetail, { title, claim, check: chosen }: Chosen, clauseId: string | undefined, name: (model: string) => string): Why {
  const row = (more: Partial<Why>): Why => ({ title, by: `Dobby, with ${name(job.model)}`, at: null, event_seq: null, rests_on: [], checked: "No.", if_wrong: "", open_ref: "", ...more });
  if (claim) {
    const judges = [...new Set(claim.evidence.map(({ reviewer }) => reviewer).filter(Boolean))].map(name);
    return row({
      rests_on: claim.evidence.map(({ id, source_id, quote }) => ({ text: quote, source_id, evidence_id: id, ref: "", guess: false })),
      checked: judges.length > 0 ? `${judges.join(" and ")} compared it with its source.` : speaks(claim) || "No.",
    });
  }
  const line = job.brief.clauses.find((each) => each.id === clauseId);
  const checks = chosen ? [chosen] : job.checks.filter((each) => each.clause_id === clauseId);
  return row({
    ...(line?.words && { by: job.requested_by, rests_on: [{ text: line.words, source_id: null, evidence_id: null, ref: "", guess: false }] }),
    ...(checks.length > 0 && {
      checked: checks.map(({ name: about, summary, status }) => summary || `${about}: ${becameOf[status]}.`).join(" "),
    }),
  });
}
