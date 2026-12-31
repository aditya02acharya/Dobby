import type { CheckStatus, JobDetail, JobStatus, TraceEvent } from "@/api/contract";
import type { Input, Reader, Reading } from "./inputs";
import { inputOf, isPerson, opensRound } from "./inputs";

// How the result became what it is, read from the record. A stage is what went in, what was made
// after that, and what the checks found on it. Only making something, or a wait, begins the next one:
// what comes in after something was made belongs to what is made next, and a check that ends then
// still speaks of what there was. Order and containment are all it says: the record does not know
// which finding or answer changed a version, so nothing here says "because".

export type Made = { seq: number; at: string } & (
  /** `first` is an earlier number where several versions of a file are told as one. `by` is a person who saved it, or empty. `isChecked`: some check ran while it was the newest. */
  | { kind: "version"; deliverable: string; number: number; first: number; before: number; by: string; isChecked: boolean }
  | { kind: "action"; action: string }
);

export interface Finding {
  seq: number;
  check: string;
  /** What was wrong, as the check worded it. */
  text: string;
  /** The file it looked at. Empty for a check of the whole job. */
  deliverable: string;
  /** When the same check passed later, and on which version, where the record names one. */
  passedAt: string | null;
  passedOn: number | null;
  /** Who accepted it as it is. */
  acceptedBy: string;
  /** It had failed on the version before as well. */
  still: boolean;
}

export interface Unchecked {
  seq: number;
  check: string;
  /** What it would have looked at. */
  name: string;
}

/** A stretch in which nothing was done, because somebody or something was waited for, or it was paused. */
export interface Wait {
  reason: string;
  from: string;
  /** Null while it still waits. */
  to: string | null;
  /** The person who gave what was waited for, or who paused it. Empty where that was nobody. */
  by: string;
}

export interface Stage {
  /** First and last entry of the record that belong to it. */
  from: number;
  to: number;
  /** Before what was made here. Several only where stages were merged. */
  waits: Wait[];
  inputs: Input[];
  made: Made[];
  findings: Finding[];
  /** How many checks passed. */
  passed: number;
  /** What could not be checked, unless the same check had a word later. */
  notMade: Unchecked[];
  /** For how long it was checked, in seconds. */
  checked: number;
}

export interface Round {
  number: number;
  at: string;
  stages: Stage[];
  /** How often Dobby handed in without having made anything. */
  tries: number;
  ended: { status: JobStatus; headline: string; at: string } | null;
}

/** Waits shorter than this are not worth a break. */
const SHORTEST_WAIT = 60_000;
const RESTS = /^(waiting|paused)$/;
const GIVES = /^(question\.answered|action\.decided)$/;
const MADE = /^(deliverable\.version|action\.(decided|started|finished))$/;

export function roundsOf(events: readonly TraceEvent[], job: JobDetail): Round[] {
  const telling = new Telling(job, events[0]);
  for (const event of events) telling.add(event);
  return telling.end();
}

/** Goes through the record once. */
class Telling {
  private readonly rounds: Round[] = [];
  private round: Round;
  private stage: Stage;
  /** What came in since something was made. It opens the next stage. */
  private coming: Input[] = [];
  private waiting: (Wait & { status: string }) | null = null;
  private checkingSince: string | null = null;
  /** The last word of each check on what this stage has. */
  private readonly checks = new Map<string, Pick<Finding, "seq" | "text" | "deliverable"> & { status: CheckStatus; name: string }>();
  private readonly latest = new Map<string, number>();
  private readonly failing = new Map<string, Finding>();
  private readonly known = new Set<string>();
  private readonly happened = new Set<string>();
  /** Instruction, then the assistants that got it, and whether each has read it. */
  private readonly told = new Map<string, Map<string, boolean>>();

  private readonly job: JobDetail;

  constructor(job: JobDetail, first: TraceEvent | undefined) {
    this.job = job;
    this.round = { number: 1, at: first?.at ?? job.created_at, stages: [], tries: 0, ended: null };
    this.stage = blank(first?.seq ?? 0);
  }

  add(event: TraceEvent): void {
    const { seq, at, type, actor, data } = event;
    const status = type === "job.status" ? String(data["status"]) : "";
    if (this.waiting && (GIVES.test(type) || type === "limits.changed" || type === "outcome" || (status !== "" && status !== this.waiting.status))) this.goOn(seq, at, GIVES.test(type) ? actor : "");
    // A round begins with the words that open it. Going back to an earlier one brings its files before the round is opened.
    const opens = type === "round.opened" ? Number(data["number"]) : type === "command.received" ? opensRound(this.job.commands.find(({ id }) => id === data["command_id"]), this.job)?.number : undefined;
    if (opens !== undefined && opens !== this.round.number) {
      this.closeRound();
      this.round = { number: opens, at, stages: [], tries: 0, ended: null };
      this.stage = blank(seq);
    }
    const input = inputOf(event, this.job);
    // Going back is about the files that stand there already. A standstill that goes on is told once.
    if (input && type === "round.restored") this.stage.inputs.push(input);
    else if (input && !(input.kind === "stuck" && this.open.at(-1)?.kind === "stuck")) this.open.push(input);
    // What nobody decided in time did not happen.
    if (MADE.test(type) || (type === "action.voided" && data["status"] === "expired")) this.make(event);
    else if (type === "command.withdrawn") this.takeBack(event);
    else if (type.startsWith("strand.")) this.assist(event);
    else if (type === "source.added") this.source(event);
    else if (type === "tool.finished") this.read(event);
    else if (type === "check.finished") this.check(event);
    else if (type === "job.phase") this.phase(String(data["phase"]), at);
    else if (RESTS.test(status)) this.rest(status, status === "paused" ? "paused" : String(data["waiting_for"]), at, status === "paused" && isPerson(actor) ? actor : "");
    else if (type === "outcome") this.round.ended = { status: data["status"] as JobStatus, headline: words(data["headline"]), at };
    this.stage.to = seq;
  }

  end(): Round[] {
    if (this.waiting) {
      const { status: _, ...wait } = this.waiting;
      this.next(this.stage.to);
      this.stage.waits = [wait];
      for (const { id, status, proposed_at } of this.job.actions) if (status === "proposed") this.stage.made.push({ kind: "action", seq: this.stage.from, at: proposed_at, action: id });
    }
    this.closeRound();
    for (const input of this.rounds.flatMap(({ stages }) => stages).flatMap(({ inputs }) => inputs)) {
      const told = input.kind === "said" && this.told.get(input.command);
      if (told) input.heard = { told: told.size, read: [...told.values()].filter(Boolean).length };
    }
    return this.rounds;
  }

  private get stages(): Stage[] {
    return [...this.rounds, this.round].flatMap((each) => each.stages).concat(this.stage);
  }

  /** Where the next thing that comes in belongs. */
  private get open(): Input[] {
    return this.stage.made.length > 0 || this.checks.size > 0 ? this.coming : this.stage.inputs;
  }

  private closeRound(): void {
    if (this.coming.length > 0) this.next(this.stage.to);
    this.close();
    if (this.round.ended) for (const input of this.round.stages.flatMap(({ inputs }) => inputs)) if (input.kind === "open") input.kind = input.text ? "assumed" : "unanswered";
    this.rounds.push(this.round);
  }

  private close(): void {
    const { stage } = this;
    for (const [check, { status, seq, text, name, deliverable }] of this.checks) {
      if (status === "passed") stage.passed += 1;
      if (status === "could_not_run") stage.notMade.push({ seq, check, name });
      if (status !== "failed") continue;
      const finding: Finding = { seq, check, text, deliverable, passedAt: null, passedOn: null, acceptedBy: "", still: this.failing.has(check) };
      this.failing.set(check, finding);
      stage.findings.push(finding);
    }
    this.checks.clear();
    if (stage.inputs.length + stage.made.length + stage.findings.length + stage.passed + stage.notMade.length + stage.waits.length > 0) this.round.stages.push(stage);
  }

  private next(seq: number): void {
    const from = this.coming[0]?.seq ?? seq;
    this.close();
    if (this.stage.from < from) this.stage.to = from - 1;
    this.stage = { ...blank(from), to: seq, inputs: this.coming };
    this.coming = [];
  }

  private rest(status: string, reason: string, from: string, by: string): void {
    if (this.waiting) return;
    this.waiting = { status, reason, from, to: null, by };
    this.checkedUntil(from); // nobody checks while it rests
  }

  /** `giver`: who gave what was waited for. Any other end leaves that open. */
  private goOn(seq: number, at: string, giver: string): void {
    const { status: _, ...wait } = this.waiting!;
    this.waiting = null;
    if (this.checkingSince) this.checkingSince = at;
    if (Date.parse(at) - Date.parse(wait.from) < SHORTEST_WAIT) return;
    this.next(seq);
    this.stage.waits = [{ ...wait, to: at, by: isPerson(giver) ? giver : wait.by }];
  }

  private make({ seq, at, type, data }: TraceEvent): void {
    const { made } = this.stage;
    const isNext = this.checks.size > 0 || (made.length > 0 && this.coming.length > 0);
    if (type !== "deliverable.version") {
      const action = String(data["action_id"]);
      if (this.happened.has(action)) return;
      this.happened.add(action);
      if (isNext) this.next(seq);
      this.stage.made.push({ kind: "action", seq, at, action });
      return;
    }
    const deliverable = String(data["deliverable_id"]);
    // Several files belong to one stage as long as nothing was checked and none of them came twice.
    if (isNext || made.some((each) => each.kind === "action" || each.deliverable === deliverable)) this.next(seq);
    const number = Number(data["version"]);
    this.stage.made.push({ kind: "version", seq, at, deliverable, number, first: number, before: this.latest.get(deliverable) ?? 0, by: isPerson(words(data["author"])) ? words(data["author"]) : "", isChecked: false });
    this.latest.set(deliverable, number);
  }

  private check({ seq, at, actor, data }: TraceEvent): void {
    const id = String(data["check_id"]);
    const status = data["status"] as CheckStatus;
    const now = this.checks.get(id);
    // Accepting a failure does not undo it.
    if (status === "waived" && now?.status === "failed") {
      this.checks.delete(id);
      this.stage.findings.push({ seq: now.seq, check: id, text: now.text, deliverable: now.deliverable, passedAt: null, passedOn: null, acceptedBy: actor, still: this.failing.delete(id) });
      return;
    }
    // It can come after something else was made, and is then drawn there.
    if (status !== "waived") for (const each of this.stages.flatMap(({ made }) => made)) if (each.kind === "version" && each.number === this.latest.get(each.deliverable)) each.isChecked = true;
    const earlier = this.failing.get(id);
    if (status === "waived" && earlier) earlier.acceptedBy = actor;
    // A check of the whole job, over several files, names no version.
    else if (status === "passed" && earlier) Object.assign(earlier, { passedAt: at, passedOn: Number(data["version"]) || null });
    // The last word on what could not be checked is enough.
    for (const stage of this.stages) stage.notMade = stage.notMade.filter(({ check }) => check !== id);
    const known = this.job.checks.find((each) => each.id === id);
    // "Requirement 2" is a number that nobody knows here. The line of the brief says what was asked.
    const name = this.job.brief.clauses.find((each) => each.id === (data["clause_id"] ?? known?.clause_id))?.text || words(data["name"]) || known?.name || "A check failed";
    this.checks.set(id, { status, seq, name, deliverable: words(data["deliverable_id"]), text: words(data["summary"]) || words(data["reason"]) || name });
    if (status === "passed" || status === "waived") this.failing.delete(id);
  }

  private takeBack({ at, actor, data }: TraceEvent): void {
    const inputs = this.stages.flatMap((each) => each.inputs).concat(this.coming);
    const said = inputs.find((each) => each.kind === "said" && each.command === data["command_id"]);
    // Whether it still is, the job says.
    if (said?.kind === "said" && said.takenBack) said.takenBack = { who: actor, at };
  }

  private phase(phase: string, at: string): void {
    this.checkedUntil(at);
    this.checkingSince = phase === "check" ? at : null;
    if (phase === "check" && this.stage.made.length === 0) this.round.tries += 1;
  }

  private checkedUntil(at: string): void {
    if (!this.checkingSince) return;
    this.stage.checked += (Date.parse(at) - Date.parse(this.checkingSince)) / 1000;
    this.checkingSince = at;
  }

  private assist({ seq, at, type, data }: TraceEvent): void {
    const strand = this.job.strands.find((each) => each.id === data["strand_id"]);
    if (strand?.role !== "assistant") return;
    if (type === "strand.started") this.readerOf(strand.id, seq, at);
    if ((type !== "strand.told" && type !== "strand.read") || strand.status !== "running") return;
    const command = String(data["command_id"]);
    this.told.set(command, (this.told.get(command) ?? new Map<string, boolean>()).set(strand.id, type === "strand.read"));
  }

  private source({ seq, at, data }: TraceEvent): void {
    // What a person handed over is told as material.
    if (data["kind"] !== "file") this.readingAt(seq, at).sources.push(String(data["source_id"]));
  }

  /** Who read it, where the record says so. */
  private read({ seq, at, data }: TraceEvent): void {
    const source = (data["result"] as Record<string, unknown> | null)?.["source_id"];
    if (typeof source !== "string" || this.known.has(source) || this.job.sources.find((each) => each.id === source)?.kind === "file") return;
    this.known.add(source);
    this.readerOf(String(data["strand_id"]), seq, at).sources.push(source);
  }

  private readingAt(seq: number, at: string): Reading {
    const here = this.open.find((each) => each.kind === "read");
    if (here) return here;
    const reading: Reading = { kind: "read", seq, at, sources: [], readers: [] };
    this.open.push(reading);
    return reading;
  }

  private readerOf(id: string, seq: number, at: string): Reader {
    const { readers } = this.readingAt(seq, at);
    const known = readers.find((each) => each.strand === id);
    if (known) return known;
    const strand = this.job.strands.find((each) => each.id === id);
    const isAssistant = strand?.role === "assistant";
    const isGoing = isAssistant && strand.status === "running" && this.job.outcome === null;
    const reader: Reader = { strand: id, title: isAssistant ? strand.title : "", seq, sources: [], doing: isGoing ? strand.activity || "At work" : "", gaveUp: strand?.status === "failed" };
    readers.push(reader);
    return reader;
  }
}

const words = (value: unknown): string => (typeof value === "string" ? value : "");

function blank(seq: number): Stage {
  return { from: seq, to: seq, waits: [], inputs: [], made: [], findings: [], passed: 0, notMade: [], checked: 0 };
}
