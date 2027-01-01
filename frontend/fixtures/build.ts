import type {
  Action,
  Check,
  CheckStatus,
  Choice,
  Claim,
  ClaimKind,
  ClaimMark,
  Clause,
  CodeChanges,
  Command,
  Deliverable,
  DeliverableContent,
  DeliverableVersion,
  Digest,
  EffectiveLimits,
  Evidence,
  FileInfo,
  Guess,
  JobCard,
  JobDetail,
  JobStatus,
  Limits,
  LimitSource,
  Material,
  Proof,
  Question,
  Receipt,
  Round,
  Source,
  SpendSummary,
  Strand,
} from "../src/api/contract.ts";
import type { PageContent } from "../src/api/changes.ts";
import { at } from "./clock.ts";

// Builders that fill in what a fixture does not care about. When the contract gains a field, the
// type checker points here.

export const ME = "Mara Lindqvist";
export const WRITER = "gw_house/heron-large";
export const REVIEWER = "gw_house/quarry-2";

/** A stand-in for a SHA-256 that is stable and looks the part. */
export function hash(text: string): string {
  let state = 0x811c9dc5;
  let result = "";
  for (let round = 0; round < 8; round += 1) {
    for (const character of `${round}${text}`) state = Math.imul(state ^ character.codePointAt(0)!, 0x01000193) >>> 0;
    result += state.toString(16).padStart(8, "0");
  }
  return result;
}

export const defaultLimits: Limits = {
  budget_usd: "12.00",
  budget_firm: true,
  deadline_at: null,
  working_minutes: 180,
  source_mode: "open",
  as_of: null,
  freshness_days: null,
  allowed_domains: [],
  blocked_domains: [],
  permissions: { inspect: "allow", draft: "allow", change: "allow", share: "ask", publish: "ask", spend: "ask" },
  allowed_models: [],
  allow_unknown_price: false,
  require_no_training: true,
};

/** What the server keeps for standing work: only what somebody set, and nothing for the rest. */
export const unsetLimits: Limits = { ...defaultLimits, budget_usd: null, working_minutes: null, permissions: {} };

export function limits(set: Partial<Limits> = {}, sources: LimitSource[] = []): EffectiveLimits {
  const named = new Set(sources.map((each) => each.field));
  const rest: LimitSource[] = Object.keys(defaultLimits)
    .filter((field) => !named.has(field))
    .map((field) => ({ field, layer: field in set ? "job" : "default", clause_id: null }));
  return { ...defaultLimits, ...set, sources: [...sources, ...rest] };
}

export function clause(number: number, text: string, more: Partial<Clause> = {}): Clause {
  return {
    id: `cl_${number}`,
    number,
    text,
    origin: "read",
    required: true,
    active: true,
    how_checked: "",
    deliverable_ids: [],
    words: "",
    command_id: null,
    round: 1,
    changed_by: [],
    changes: null,
    why: "",
    kept_by: "",
    ...more,
  };
}

export function check(id: string, clauseNumber: number | null, name: string, status: CheckStatus, more: Partial<Check> = {}): Check {
  const ran = status !== "not_run" && status !== "running";
  return {
    id: `ck_${id}`,
    name,
    description: "",
    method: "code",
    status,
    required: true,
    clause_id: clauseNumber === null ? null : `cl_${clauseNumber}`,
    deliverable_id: null,
    version: null,
    summary: "",
    proofs: [],
    ran_at: ran ? at("10:33") : null,
    attempts: ran ? 1 : 0,
    waived_by: null,
    waived_reason: null,
    reviewer: "",
    same_model_review: false,
    shows: "",
    not_tried: [],
    accepted_in: null,
    accepted_finding: "",
    was: null,
    objection: "",
    judged_again: false,
    ...more,
  };
}

/** What a reviewer quotes from a file to show where it answers a line of the brief. */
export function quoted(words: string, deliverableId: string, number: number): Proof {
  return { label: "Where", kind: "text", content: words, deliverable_id: deliverableId, version: number, page: null };
}

export function source(number: number, title: string, more: Partial<Source> = {}): Source {
  return {
    id: `src_${number}`,
    number,
    kind: "web",
    title,
    author: "",
    publisher: "",
    published_at: null,
    version: "",
    url: null,
    file_id: null,
    retrieved_at: at("09:20"),
    sha256: hash(title),
    private: false,
    size_chars: 18_400,
    ...more,
  };
}

export function passage(sourceNumber: number, quote: string, more: Partial<Evidence> = {}): Evidence {
  return {
    id: `ev_${hash(quote).slice(0, 8)}`,
    source_id: `src_${sourceNumber}`,
    quote,
    locator: "",
    start: null,
    end: null,
    before: "",
    after: "",
    located: "exact",
    support: "supported",
    support_note: "",
    warnings: [],
    reviewer: REVIEWER,
    same_model_review: false,
    judged_words: "",
    ...more,
  };
}

export function claim(number: number, text: string, evidence: Evidence[], more: Partial<Claim> = {}): Claim {
  const kind: ClaimKind = "finding";
  return {
    id: `cm_${number}`,
    number,
    text,
    kind,
    working: "",
    inputs: [],
    guesses: [],
    warnings: [],
    deliverable_ids: [],
    evidence: evidence.map((each) => (each.judged_words ? each : { ...each, judged_words: text })),
    ...more,
  };
}

export function version(number: number, created: string, more: Partial<DeliverableVersion> = {}): DeliverableVersion {
  return {
    number,
    author: "agent",
    note: "",
    created_at: at(created),
    size_bytes: 9_400 + number * 310,
    sha256: hash(`version ${number} ${created}`),
    page_count: 0,
    render_note: "",
    ...more,
  };
}

export function deliverable(
  id: string,
  kind: Deliverable["kind"],
  title: string,
  filename: string,
  versions: DeliverableVersion[],
  more: Partial<Deliverable> = {},
): Deliverable {
  const types: Record<string, string> = {
    md: "text/markdown",
    html: "text/html",
    xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    zip: "application/zip",
  };
  const extension = filename.split(".").at(-1) ?? "";
  return {
    id,
    kind,
    title,
    filename,
    media_type: types[extension] ?? "application/octet-stream",
    current_version: versions.at(-1)?.number ?? 0,
    versions,
    locked: [],
    stale_reason: null,
    base: null,
    look: null,
    repairs: false,
    covers: [],
    same_as: null,
    used: "here",
    beside: "",
    formats: extension === "md" ? ["docx", "pdf", "md"] : [extension],
    ...more,
  };
}

/**
 * Finds the words before each `[^c12]`, as the server does: back to the previous marker or the
 * start of the sentence, cell or line.
 */
export function claimMarks(text: string): ClaimMark[] {
  const marks: ClaimMark[] = [];
  let previousEnd = 0;
  for (const match of text.matchAll(/\[\^c(\d+)\]/g)) {
    const between = text.slice(previousEnd, match.index);
    const last = marks.at(-1);
    if (last && between.trim() === "") {
      marks.push({ ...last, claim_number: Number(match[1]), marker_end: match.index + match[0].length });
    } else {
      const boundary = Math.max(
        ...[...between.matchAll(/(?:[.!?]["”*]?\s+|\n\s*\n(?:>\s*)?|\n\s*(?:[-*]|\d+\.|#+)\s+|\|\s*)/g)].map((stop) => stop.index + stop[0].length),
        0,
      );
      const words = between.slice(boundary);
      const lead = /^(?:[-*#>]\s+)?[\s,;:.)]*(?:(?:and|but)\s+)?/.exec(words)?.[0].length ?? 0;
      const start = previousEnd + boundary + lead;
      marks.push({
        claim_number: Number(match[1]),
        start,
        end: match.index - (between.length - between.trimEnd().length),
        marker_end: match.index + match[0].length,
      });
    }
    previousEnd = match.index + match[0].length;
  }
  return marks;
}

export function content(id: string, number: number, text: string | null, more: Partial<DeliverableContent> = {}): DeliverableContent {
  return {
    deliverable_id: id,
    version: number,
    media_type: "text/markdown",
    text,
    marks: text === null ? [] : claimMarks(text),
    sheet: [],
    ...more,
  };
}

export function file(id: string, name: string, more: Partial<FileInfo> = {}): FileInfo {
  return {
    id,
    name,
    media_type: name.endsWith(".pdf") ? "application/pdf" : "text/csv",
    size_bytes: 84_210,
    sha256: hash(name),
    private: true,
    readable: true,
    note: "",
    uploaded_at: at("08:52"),
    receipt: receipt(""),
    origin: { how: "uploaded", job_id: null, job_title: "", deliverable_id: null, version: null, partial: false },
    has_look: /\.(pp|po|do)[a-z]+$/.test(name),
    with_it: [],
    ...more,
  };
}

/** What was found in a file, such as "312 pages". */
export function receipt(what: string, more: Partial<Receipt> = {}): Receipt {
  return { what, unit: "", total: 0, missing: [], not_runnable: [], secrets: [], ...more };
}

/** A file as an item of a job. Unless `more` says otherwise, it is there for its facts. */
export function material(letter: string, name: string, more: Partial<Material> = {}): Material {
  return {
    ...file(`file_${letter.toLowerCase()}_${hash(name).slice(0, 6)}`, name),
    letter,
    path: name,
    group: "",
    use: "facts",
    use_origin: "default",
    quotable: true,
    show_secrets: false,
    rules: [],
    covered: { words: "", shown: 0, of: 0, by_program: false },
    replaced_by: null,
    added_at: at("08:52"),
    command_id: null,
    ...more,
  };
}

export function strand(id: string, title: string, more: Partial<Strand> = {}): Strand {
  return {
    id,
    role: "lead",
    title,
    assignment: "",
    model: WRITER,
    status: "running",
    steps: 1,
    spent_usd: "0.00",
    activity: "",
    result: "",
    round: 1,
    lines: [],
    sources: [],
    facts: [],
    claims: [],
    ...more,
  };
}

export function command(id: string, text: string, more: Partial<Command> = {}): Command {
  return {
    id,
    number: 1,
    kind: "steer",
    timing: "after_step",
    text,
    put_together: false,
    clause_id: null,
    deliverable_id: null,
    passage: "",
    status: "applied",
    by: ME,
    at: at("09:52"),
    applied_at: at("09:53"),
    applied_at_step: 31,
    materials: [],
    places: [],
    round: 1,
    strand_id: null,
    standing: "in_force",
    lines: [],
    read_by: [],
    handed_back: [],
    releases: [],
    ...more,
  };
}

export function jobRound(number: number, opened: string, more: Partial<Round> = {}): Round {
  return {
    number,
    status: "done",
    by: ME,
    opened_at: at(opened),
    closed_at: null,
    from_round: null,
    command_id: null,
    text: "",
    instructions: [],
    lines: [],
    files: [],
    materials: [],
    outcome: null,
    model: WRITER,
    spent_usd: "0.00",
    working_seconds: 0,
    ...more,
  };
}

export function action(id: string, title: string, more: Partial<Action>): Action {
  return {
    id,
    tool: "email",
    verb: "share",
    title,
    destination: "",
    destination_note: "",
    terms: "",
    payload: {},
    preview: "",
    fingerprint: hash(`${id} ${title}`),
    status: "proposed",
    reversible: false,
    reason: "",
    exposure: [],
    proposed_at: at("10:36"),
    expires_at: null,
    decided_by: null,
    decided_at: null,
    guidance: "",
    receipt: "",
    replaces_id: null,
    changes: [],
    ...more,
  };
}

export function spend(spent: string, held: string, limit: string | null, more: Partial<SpendSummary> = {}): SpendSummary {
  return {
    spent_usd: spent,
    round_usd: spent,
    reserved_usd: held,
    limit_usd: limit,
    unknown_calls: 0,
    calls: Math.max(1, Math.round(Number(spent) * 14)),
    input_tokens: Math.round(Number(spent) * 210_000),
    cached_tokens: Math.round(Number(spent) * 120_000),
    output_tokens: Math.round(Number(spent) * 9_000),
    by_purpose: {},
    ...more,
  };
}

// --- Whole jobs ---------------------------------------------------------------------------------

export interface JobFixture {
  /** Actions that a newer version overtakes at the moment somebody decides on them, by id. */
  overtakes?: Record<string, Action>;
  detail: JobDetail;
  /** One entry for each stored version. */
  contents: DeliverableContent[];
  /** Full text of sources, by id. Others get a text made from their quoted passages. */
  sourceTexts?: Record<string, string>;
  /** Text to send over the event stream as if it were being written. */
  drafting?: { deliverableId: string; text: string };
  /** What was changed in a program, the files of a project (null when it is no text), the page that runs and what it asks, by deliverable. */
  changes?: Record<string, CodeChanges>;
  projects?: Record<string, Record<string, string | null>>;
  sites?: Record<string, Record<string, { type: string; body: string }>>;
  questions?: Record<string, PageContent>;
  /** What a file shows that is itself a picture, by deliverable. */
  pictures?: Record<string, string>;
  /** How a choice comes out after a change, by the criterion and how much it then counts: "price none". */
  weighed?: Record<string, Choice>;
}

type Given = Pick<JobDetail, "id" | "title" | "request" | "status" | "spend"> & Partial<JobDetail>;

const DONE = new Set<JobStatus>(["complete", "partial", "blocked", "cancelled"]);

/** As `jobs/guesses.py` has them: open points with an assumption, then assumed lines that no point is about. */
export function guessesOf(clauses: readonly Clause[], questions: readonly Question[]): Guess[] {
  const points = questions.filter((each) => each.answer === null && each.assumption !== "");
  const about = new Set(questions.map((each) => each.clause_id));
  return [
    ...points.map((each) => ({ ref: `p${each.number}`, text: each.assumption, why: each.why, changes: each.changes, question_id: each.id, clause_id: each.clause_id })),
    ...clauses
      .filter((each) => each.origin === "assumed" && each.active && !about.has(each.id))
      .map((each) => ({ ref: `line ${each.number}`, text: each.text, why: each.why, changes: each.changes ?? "result", question_id: null, clause_id: each.id })),
  ];
}

/** What a job has that ended before there were digests. */
export const nothingToDigest: Digest = { asks: [], still_to_do: [], look_at: [], minor: [], came_of_it: "" };

/** An open point that was asked and that nobody has answered. */
export function question(number: number, text: string, more: Partial<Question> = {}): Question {
  return {
    id: `qu_${number}`,
    number,
    text,
    why: "",
    options: [],
    assumption: "",
    changes: "result",
    clause_id: null,
    asked: true,
    answer: null,
    agreed: false,
    asked_at: at("09:00"),
    answered_at: null,
    ...more,
  };
}

/** Fills in a job and works out the counts on its card from its records, so that they always agree. */
export function job(given: Given): JobDetail {
  const clauses = given.brief?.clauses ?? [];
  const checks = given.checks ?? [];
  const needed = clauses.filter((each) => each.active && each.required);
  const met = needed.filter((each) => {
    const own = checks.filter((one) => one.clause_id === each.id && one.required);
    return own.length > 0 && own.every((one) => one.status === "passed" || one.status === "waived");
  });
  const open = [
    ...(given.questions ?? []).filter((each) => each.answer === null && each.asked),
    ...(given.actions ?? []).filter((each) => each.status === "proposed" || each.status === "unknown"),
  ];
  const done = DONE.has(given.status);
  return {
    mode: "substantial",
    phase: done ? "done" : "work",
    activity: "",
    away: null,
    headline: given.outcome?.headline ?? "",
    model: WRITER,
    review_model: REVIEWER,
    requested_by: ME,
    created_at: at("08:52"),
    updated_at: at("10:38"),
    finished_at: given.outcome?.decided_at ?? null,
    clauses_met: met.length,
    clauses_total: needed.length,
    gaps: given.outcome?.gaps.length ?? 0,
    needs: open.length,
    not_ready: [],
    not_checked: [],
    spent_usd: given.spend.spent_usd,
    limit_usd: given.spend.limit_usd,
    failed_checks: checks.filter((each) => each.status === "failed").length,
    deadline_at: given.limits?.deadline_at ?? null,
    unread: false,
    nothing_new_since: given.stall?.since ?? null,
    standing_id: null,
    deliverable_kinds: (given.deliverables ?? []).map((each) => each.kind),
    brief: { version: 0, purpose: "", audience: "", success: "", clauses: [] },
    limits: limits({ budget_usd: given.spend.limit_usd }),
    questions: [],
    guesses: guessesOf(clauses, given.questions ?? []),
    may_answer: [],
    deliverables: [],
    sources: [],
    claims: [],
    conflicts: [],
    facts: [],
    checks: [],
    actions: [],
    choices: [],
    milestones: [],
    decisions: [],
    strands: [],
    commands: [],
    files: given.materials ?? [],
    materials: [],
    time: { working_seconds: 1_560, waiting_seconds: 0, working_limit_seconds: 10_800, deadline_at: null, unlikely_to_fit: null, round_working_seconds: 1_560 },
    stall: null,
    news: null,
    outcome: null,
    if_stopped_now: null,
    verdict: null,
    kept_used: [],
    suggestion: null,
    prompt_versions: { lead: "1", triage: "1", support_review: "1" },
    viewers: [],
    approvers: [],
    round: 1,
    rounds: [],
    said_share: 0,
    ...given,
  };
}

/** The part of a job that lists show. */
export function card(detail: JobDetail): JobCard {
  const fields: Record<keyof JobCard, true> = {
    id: true,
    title: true,
    request: true,
    mode: true,
    phase: true,
    status: true,
    activity: true,
    headline: true,
    model: true,
    requested_by: true,
    created_at: true,
    updated_at: true,
    finished_at: true,
    clauses_met: true,
    clauses_total: true,
    gaps: true,
    needs: true,
    not_ready: true,
    not_checked: true,
    spent_usd: true,
    limit_usd: true,
    failed_checks: true,
    deadline_at: true,
    unread: true,
    nothing_new_since: true,
    standing_id: true,
    deliverable_kinds: true,
    round: true,
  };
  return Object.fromEntries((Object.keys(fields) as (keyof JobCard)[]).map((key) => [key, detail[key]])) as unknown as JobCard;
}
