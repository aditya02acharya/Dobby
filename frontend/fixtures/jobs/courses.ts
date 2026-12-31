import type { Action, CheckStatus, Deliverable, DeliverableContent, JobDetail, JobStatus, Outcome, SheetPreview, TraceEvent } from "../../src/api/contract.ts";
import type { JobFixture } from "../build.ts";
import { action, check, command, content, deliverable, hash, job, jobRound, material, ME, nothingToDigest, question, source, spend, strand } from "../build.ts";

// Jobs with a way to look back on, for *How it went*. Each is told in the order in which it
// happened, and the record and the job come out of the same words. Types and data of the entries
// are the engine's.

/** The record of these jobs. Of all others it is made out of the job. */
export const told = new Map<string, TraceEvent[]>();

type Result = CheckStatus | [status: CheckStatus, summary: string];

class Telling {
  private readonly detail: JobDetail;
  private readonly events: TraceEvent[] = [];
  private readonly contents: DeliverableContent[] = [];
  private now: number;

  constructor(id: string, title: string, request: string, begins: string, by = ME) {
    this.now = Date.parse(begins);
    this.detail = job({ id, title, request, status: "running", requested_by: by, created_at: begins, spend: spend("1.20", "0", "12.00") });
    this.event("job.created", {}, by);
    this.event("job.phase", { phase: "work" });
    this.detail.rounds.push(jobRound(1, "08:00", { opened_at: begins, by, text: request, status: "open" }));
  }

  private get moment(): string {
    return new Date(this.now).toISOString();
  }

  private event(type: string, data: TraceEvent["data"], actor = "engine"): number {
    return this.events.push({ seq: this.events.length + 1, job_id: this.detail.id, type, actor, at: this.moment, data });
  }

  after(minutes: number): this {
    this.now += minutes * 60_000;
    return this;
  }

  says(text: string, by = ME): this {
    const id = `cmd_${this.detail.commands.length + 1}`;
    this.detail.commands.push(command(id, text, { number: this.detail.commands.length + 1, by, at: this.moment, applied_at: this.moment, round: this.detail.round }));
    this.event("command.received", { command_id: id, kind: "steer" }, by);
    for (const { id: strandId, role, status } of this.detail.strands) if (role === "assistant" && status === "running") this.event("strand.told", { strand_id: strandId, command_id: id });
    return this;
  }

  /** Takes back what was said last. */
  takesBack(by = ME): this {
    const last = this.detail.commands.at(-1)!;
    Object.assign(last, { status: "withdrawn", standing: "withdrawn" });
    this.event("command.withdrawn", { command_id: last.id, withdrawn: true }, by);
    return this;
  }

  pauses(minutes: number, by = ME): this {
    for (const [kind, status] of [["pause", "paused"], ["resume", "queued"]] as const) {
      const id = `cmd_${this.detail.commands.length + 1}`;
      this.detail.commands.push(command(id, "", { number: this.detail.commands.length + 1, kind, by, at: this.moment, round: this.detail.round }));
      this.event("command.received", { command_id: id, kind }, by);
      this.event("job.status", { status, waiting_for: "" }, by);
      if (kind === "pause") this.after(minutes);
    }
    return this;
  }

  assumes(text: string, assumption: string): this {
    const asked = question(this.detail.questions.length + 1, text, { assumption, asked: false, asked_at: this.moment, why: "The brief does not say it." });
    this.detail.questions.push(asked);
    this.event("question.asked", { question_id: asked.id, asked: false, text });
    return this;
  }

  /** Asks, waits for so many minutes, and goes on with the answer. */
  asks(text: string, minutes: number, answer: string, by = ME): this {
    const asked = question(this.detail.questions.length + 1, text, { asked_at: this.moment, answer });
    this.detail.questions.push(asked);
    this.event("question.asked", { question_id: asked.id, asked: true, text });
    this.waits("question").after(minutes);
    asked.answered_at = this.moment;
    this.event("question.answered", { question_id: asked.id }, by);
    return this.goesOn(by);
  }

  asksInVain(text: string, minutes: number): this {
    const asked = question(this.detail.questions.length + 1, text, { asked_at: this.moment });
    this.detail.questions.push(asked);
    this.event("question.asked", { question_id: asked.id, asked: true, text });
    return this.waits("question").after(minutes);
  }

  /** Asks to do things outside, waits for so many minutes, and does what was approved. */
  does(titles: string[], minutes: number, status: Action["status"] = "confirmed", by = ME, receipt = ""): this {
    const acts = titles.map((title) => action(`act_${this.detail.actions.length + 1}_${hash(title).slice(0, 4)}`, title, { proposed_at: this.moment, status, decided_by: by, receipt }));
    this.detail.actions.push(...acts);
    for (const { id, title } of acts) this.event("action.proposed", { action_id: id, status: "proposed", title });
    this.waits("approval").after(minutes);
    for (const each of acts) {
      each.decided_at = this.moment;
      this.event("action.decided", { action_id: each.id, status: status === "denied" ? "denied" : "approved", title: each.title }, by);
    }
    this.goesOn(by);
    if (status !== "denied") for (const { id, title } of acts) this.event("action.finished", { action_id: id, status, title });
    return this;
  }

  waits(reason: string): this {
    this.event("job.status", { status: "waiting", waiting_for: reason });
    return this;
  }

  private goesOn(by: string): this {
    this.event("job.status", { status: "queued", waiting_for: "" }, by);
    return this;
  }

  /** So many sources for each assistant. One without any gave up. */
  reads(assistants: Record<string, number>, isOver = true): this {
    const strands = Object.keys(assistants).map((title) => {
      const id = `st_${this.detail.strands.length + 1}`;
      this.detail.strands.push(strand(id, title, { role: "assistant", status: "running", activity: "reading a page", round: this.detail.round }));
      this.event("strand.started", { strand_id: id, role: "assistant", title });
      return id;
    });
    for (const [index, [title, sources]] of Object.entries(assistants).entries()) {
      for (let page = 1; page <= sources; page += 1) this.source(`${title}, page ${page}`, strands[index]);
      if (!isOver) continue;
      const status = sources > 0 ? "done" : "failed";
      this.detail.strands.find(({ id }) => id === strands[index])!.status = status;
      this.event("strand.finished", { strand_id: strands[index]!, title, status, reported: sources > 0 });
    }
    return this;
  }

  private source(title: string, by = ""): void {
    const read = source(this.detail.sources.length + 1, title, { retrieved_at: this.moment });
    this.detail.sources.push(read);
    this.event("source.added", { source_id: read.id, number: read.number, kind: "web", title, url: null });
    this.event("tool.finished", { ok: true, tool: "read_source", strand_id: by, result: { source_id: read.id } });
  }

  getsStuck(steps: number, obstacle: string): this {
    this.event("stall.entered", { steps, obstacle, level: "nudge" });
    return this;
  }

  /** The last disagreement, decided by Dobby. */
  settles(resolution: string): this {
    const last = this.detail.conflicts.at(-1)!;
    Object.assign(last, { resolved: true, resolution, settled_by: "agent" });
    this.event("conflict.found", { conflict_id: last.id, resolved: true }, "agent");
    return this;
  }

  disagreement(summary: string, ...values: string[]): this {
    const id = `cf_${this.detail.conflicts.length + 1}`;
    const positions = values.map((value, index) => ({ source_id: `src_${index + 1}`, value, deliverable_id: null, note: "" }));
    this.detail.conflicts.push({ id, summary, effect: "", claim_ids: [], source_ids: positions.map((each) => each.source_id), positions, resolved: false, resolution: "", settled_by: "" });
    this.event("conflict.found", { conflict_id: id });
    return this;
  }

  hands(...names: string[]): this {
    const letters = names.map((_, index) => String.fromCodePoint(65 + this.detail.materials.length + index));
    this.detail.materials.push(...names.map((name, index) => material(letters[index]!, name)));
    this.event("material.added", { letters, command_id: null }, this.detail.requested_by);
    return this;
  }

  /** Saves a version. A workbook is given by its cells, a picture by its drawing. */
  writes(filename: string, made: string | SheetPreview[], { by = "agent", pages = 0, actor = by }: { by?: string; pages?: number; actor?: string } = {}): this {
    const kinds: Record<string, Deliverable["kind"]> = { xlsx: "spreadsheet", pptx: "slides", svg: "design", py: "software" };
    const kind = kinds[filename.split(".").at(-1)!] ?? "document";
    const id = `del_${hash(filename).slice(0, 6)}`;
    const title = filename.replace(/\.\w+$/, "");
    let file = this.detail.deliverables.find((each) => each.id === id);
    if (!file) {
      file = deliverable(id, kind, title, filename, [], kind === "design" ? { media_type: "image/svg+xml" } : {});
      this.detail.deliverables.push(file);
    }
    const number = file.versions.length + 1;
    file.versions.push({ number, author: by, note: "", created_at: this.moment, size_bytes: 9_000, sha256: hash(JSON.stringify(made)), page_count: pages, render_note: "" });
    file.current_version = number;
    this.contents.push(content(id, number, typeof made === "string" ? made : null, { media_type: file.media_type, sheet: typeof made === "string" ? [] : made }));
    this.event("deliverable.version", { deliverable_id: id, title, filename, version: number, author: by, note: "" }, actor);
    return this;
  }

  /** The same check by the same name again. `minutes` is how long all of them took. A check of the whole job names no version. */
  checks(results: Record<string, Result>, minutes = 1, ofAll = false, filename = ""): this {
    this.event("job.phase", { phase: "check" });
    this.after(minutes);
    const file = this.detail.deliverables.find((each) => each.filename === filename);
    const version = ofAll ? null : ((file ?? this.detail.deliverables[0])?.current_version ?? null);
    for (const [name, result] of Object.entries(results)) {
      const [status, summary] = typeof result === "string" ? [result, ""] : result;
      const id = `ck_${hash(name).slice(0, 6)}`;
      const row = this.detail.checks.find((each) => each.id === id);
      const now = { status, summary, version, ran_at: this.moment, attempts: (row?.attempts ?? 0) + 1 };
      if (row) Object.assign(row, now);
      else this.detail.checks.push({ ...check("", null, name, status), ...now, id });
      this.event("check.finished", { check_id: id, name, status, summary, version, deliverable_id: file?.id ?? null, clause_id: null });
    }
    this.event("job.phase", { phase: "work" });
    return this;
  }

  goesOnWith(text: string): this {
    return this.opensWith(text, () => undefined);
  }

  /** Begins from the result of an earlier round, without a word. Its files come back before the round is opened. */
  goesBackTo(number: number, filename: string, made: string): this {
    return this.opensWith("", () => {
      this.writes(filename, made, { by: ME, actor: "engine" });
      this.event("round.restored", { number }, ME);
    });
  }

  private opensWith(text: string, before: () => void): this {
    const number = this.detail.round + 1;
    const id = `cmd_${this.detail.commands.length + 1}`;
    this.detail.commands.push(command(id, text, { number: this.detail.commands.length + 1, kind: "revise", at: this.moment, round: number }));
    this.detail.rounds.push(jobRound(number, "08:00", { opened_at: this.moment, command_id: id, text, status: "open" }));
    Object.assign(this.detail, { round: number, status: "running", outcome: null, finished_at: null });
    this.event("command.received", { command_id: id, kind: "revise" }, ME);
    before();
    this.event("round.opened", { number, command_id: id }, ME);
    return this;
  }

  ends(status: JobStatus, headline: string): this {
    this.event("job.phase", { phase: "done" });
    this.event("outcome", { status, headline, gaps: 0, round: this.detail.round });
    this.event("round.closed", { number: this.detail.round, status: "done" });
    const outcome: Outcome = { status, headline, ended_by: "handed_in", summary: "", gaps: [], guesses: [], sent: [], disclosures: [], said: "", shown: [], not_tried: [], usual: [], digest: nothingToDigest, decided_at: this.moment };
    Object.assign(this.detail, { status, headline, phase: "done", outcome, finished_at: this.moment });
    Object.assign(this.detail.rounds.at(-1)!, { status: "done", closed_at: this.moment, outcome });
    return this;
  }

  done(): JobFixture {
    this.detail.updated_at = this.moment;
    this.detail.deliverable_kinds = this.detail.deliverables.map(({ kind }) => kind);
    told.set(this.detail.id, this.events);
    return { detail: this.detail, contents: this.contents };
  }
}

const many = (count: number, one: (number: number) => string) => Array.from({ length: count }, (_, index) => one(index + 1)).join("\n\n");

const heating = (rest: string) => `# Heating the museum without gas\n\nA heat pump in the yard costs least over twenty years.\n\n${many(38, (number) => `Finding ${number} compares one more building.`)}\n\n${rest}`;
/** Many sources, several assistants, a repair that helped and a fault that stayed. */
const research = new Telling("went_research", "Heating the museum without gas", "Compare the ways to heat the museum without gas: what each costs and which grants there are.", "2026-12-30T08:00:00Z")
  .assumes("Is the annex heated too?", "The annex is not part of it.")
  .reads({ "What the work costs": 9, "Which grants there are": 8, "How loud it is": 7, "What the rules for listed buildings say": 7, "What other museums did": 9, "What it costs to run": 0 })
  .disagreement("Two surveys give different costs for the same building.", "£101,000", "£131,000")
  .after(13)
  .writes("Report.md", heating("TODO: say which grant fits."))
  .checks({ "Nothing is left open": ["failed", "Still in the text: “TODO”."], "Sources support it": ["failed", "2 statements of 40 not supported."], "Disagreements are told": ["failed", "The text does not say that sources disagree."], "The file opens": "passed", "It has a summary": "passed" }, 25)
  .after(2)
  .writes("Report.md", heating("The two surveys disagree about the cost: £101,000 or £131,000."))
  .checks({ "Nothing is left open": "passed", "Sources support it": ["failed", "2 statements of 40 not supported."], "Disagreements are told": "passed", "The file opens": "passed", "It has a summary": "passed" })
  .ends("partial", "Two statements are not what their sources say.")
  .done();

const WISHES = [
  "Put the price of a day ticket first.",
  "Say “riders”, not “customers”.",
  "The letter is from the board, not from me.",
  "Leave out the history of the line.",
  "Take the sentence about the strike back in.",
  "Shorter. It has to fit on one page.",
  "End with the telephone number.",
];
const letter = (wishes: number) => `# Letter to the riders\n\nFrom January a day ticket costs £5.20.\n\n${WISHES.slice(0, wishes).map((_, index) => `Paragraph ${index + 1} follows what was said.`).join("\n\n")}`;
/** One round in which a person speaks again and again, and is waited for. */
function talk(): JobFixture {
  const telling = new Telling("went_talk", "Letter to the riders", "Write to the riders about the new prices.", "2026-12-28T09:00:00Z").after(6).writes("Letter.md", letter(0)).checks({ "It fits on a page": "passed" });
  for (const [index, wish] of WISHES.entries()) telling.after(4).says(wish, index === 3 ? "Joana Pires" : ME).after(3).writes("Letter.md", letter(index + 1)).checks({ "It fits on a page": index === 4 ? ["failed", "It runs on to a second page."] : "passed" });
  return telling
    .asks("Which number should riders ring?", 190, "0113 496 0204")
    .says("Use the office number.")
    .says("And no exclamation marks.")
    .says("The date goes on the right.")
    .says("Sign it “The board”.")
    .says("Keep “day ticket” as two words.")
    .says("Send it as a PDF.")
    .after(5)
    .writes("Letter.md", `${letter(7)}\n\nRing 0113 496 0204.`)
    .checks({ "It fits on a page": "passed" })
    .ends("complete", "Complete sentences, on one page.")
    .done();
}

const costs = (price: string): SheetPreview[] => [
  { name: "Costs", truncated: false, formulas: { D3: "=B3*C3", D4: "=B4*C4" }, rows: [["Running costs of the depots", null, null, null], ["Depot", "Buses", "Price", "Cost"], ["Harbour", "24", price, String(24 * Number(price))], ["Old town", "18", "104", "1872"], ["Station", "31", "98", "3038"]] },
  { name: "Sources", truncated: false, formulas: {}, rows: [["Tariff 2026"]] },
];
const deck = (second: string) => `# Where the money goes\n\nSix depots, one tariff\n\n---\n\n# ${second}\n\n- Harbour pays most for a bus\n\n---\n\n# What to do\n\n- Charge at night`;
const map = (colour: string) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" width="640" height="360"><rect width="640" height="360" fill="#eef1f2"/><path d="M40 290 220 120 380 210 600 60" fill="none" stroke="#7d8a91" stroke-width="10"/><g fill="${colour}"><circle cx="220" cy="120" r="26"/><circle cx="380" cy="210" r="26"/><circle cx="600" cy="60" r="18"/></g></svg>`;
/** Kinds of work that are not a text: a workbook, slides and a picture. */
const kinds = new Telling("went_kinds", "What charging costs", "Work out what charging costs at each depot. I need the figures, slides for the board and a map.", "2026-12-30T07:00:00Z")
  .hands("tariff.pdf", "buses.csv", "map.png", "last-year.xlsx", "notes.txt", "roads.geojson")
  .after(9)
  .writes("Costs.xlsx", costs("112"))
  .writes("Board.pptx", deck("Harbour costs £2,688"), { pages: 3 })
  .writes("Depots.svg", map("#1b4965"), { pages: 1 })
  .checks({ "Figures agree with the tariff": ["failed", "Costs!C3 says 112. The tariff says 121."], "The slides say what the workbook says": "passed", "Every file opens": "passed" })
  .after(5)
  .writes("Costs.xlsx", costs("121"))
  .writes("Board.pptx", deck("Harbour costs £2,904"), { pages: 3 })
  .writes("Depots.svg", map("#8a1c2b"), { pages: 1 })
  .checks({ "Figures agree with the tariff": "passed", "The slides say what the workbook says": "passed", "Every file opens": "passed" })
  .ends("complete", "Harbour costs most, £2,904 a week.")
  .done();

const news = (weeks: number) => `# What changed on the roads\n\n${many(weeks, (week) => `Week ${week}: ${week % 3 === 0 ? "Harle Road is open again." : "one lane is closed on Canal Street."}`)}`;
/** Twelve rounds. */
function weekly(): JobFixture {
  const telling = new Telling("went_rounds", "Roads, week by week", "Tell me each Monday what changed on the roads.", "2026-10-05T07:00:00Z").after(8).writes("Roads.md", news(1)).checks({ "Every closure has a source": "passed" }).ends("complete", "One closure.");
  for (let week = 2; week <= 12; week += 1) {
    telling.after(7 * 24 * 60).goesOnWith(week === 12 ? "And the last week of the year." : `Now week ${week}.`).after(8);
    if (week === 9) telling.writes("Roads.md", `${news(week)} TODO`).checks({ "Every closure has a source": ["failed", "Week 9 names no source."] }).after(4);
    telling.writes("Roads.md", news(week)).checks({ "Every closure has a source": "passed" }).ends(week === 10 ? "partial" : "complete", week === 10 ? "The council’s page did not open." : "Nothing else changed.");
  }
  return telling.done();
}

/** At work, with a word that no assistant has read yet. */
const now = new Telling("went_now", "Which stops need a roof", "Find the ten stops that need a roof most.", "2026-12-30T10:00:00Z")
  .assumes("Which stops count?", "Only stops with a timetable count.")
  .assumes("What is need?", "Need is how many people wait, and for how long.")
  .assumes("May two stops share a roof?", "Each stop gets a roof of its own.")
  .reads({ "How many wait at each stop": 5, "Where it rains most": 4, "What a roof costs": 3 }, false)
  .after(20)
  .says("Leave out the stops in the Old town.")
  .done();

const order = (gate: string) => `# طلب المضخة\n\nمضخة واحدة من طراز P-80 بسعر 1,240.\n\n${gate}`;
/** Waits of days, a refusal, and words that run from right to left. */
const letters = new Telling("went_waits", "Order the replacement pump", "اطلب مضخة بديلة تناسب الشفة القديمة.", "2026-12-11T15:30:00Z", "ليلى حداد")
  .after(2)
  .writes("Order.md", order("التسليم عند البوابة الشمالية."))
  .asks("Who signs for the delivery?", 4_380, "الورشة", "ليلى حداد")
  .writes("Order.md", order("التسليم في الورشة."))
  .does(["Order one P-80 pump for £1,240"], 4_560, "denied")
  .says("Too much. Ask them for the price without delivery.")
  .does(["Ask Velmora for a price", "Ask Harle Pumps for a price", "Ask Tollgate for a price", "Tell the workshop", "Tell the store", "Cancel the old order"], 6)
  .checks({ "The pump fits": "passed" })
  .ends("complete", "Three prices are asked for.")
  .done();

const rules = (last: string) => `# Rules of the workshop\n\nLeave the bench as you found it.\n\nWear goggles at the lathe.\n\nNobody works alone after ten.\n\nBook the kiln a day before.\n\n| Tool | Who may use it |\n|---|---|\n| Kiln | Members |\n\n${last}`;
/** Changes of mind: a pause, words taken back, a round that was dropped, one that nobody answered, and a check of the whole job. */
const turns = new Telling("went_back", "Rules for the shared workshop", "Write the rules for our workshop on one page.", "2026-12-01T09:00:00Z")
  .after(5)
  .writes("Rules.md", rules("Ask Ines."))
  .checks({ "It says whom to ask": ["failed", "“Ines” is not a full name."], "It fits on a page": "passed" }, 1, true)
  .says("Print it in blue.")
  .takesBack()
  .pauses(51 * 60)
  .after(6)
  .writes("Rules.md", rules("Ask Ines Duarte."))
  .checks({ "It says whom to ask": "passed", "It fits on a page": "passed" }, 1, true)
  .ends("complete", "One page.")
  .after(600)
  .goesOnWith("Make it funny.")
  .writes("Rules.md", "# Thou shalt not\n\nTouch the lathe without goggles, mortal.\n\nWake the kiln unannounced.")
  .checks({ "It fits on a page": "passed" })
  .says("No, this is not it.")
  .writes("Rules.md", rules("Ask Ines Duarte."))
  .checks({ "It fits on a page": "passed" })
  .says("Still not.")
  .ends("complete", "Complete")
  .after(9)
  .goesBackTo(1, "Rules.md", rules("Ask Ines Duarte."))
  .checks({ "It fits on a page": "passed" })
  .asksInVain("Which day is the workshop cleaned?", 20 * 60)
  .ends("cancelled", "Stopped before it was finished")
  .done();

/** Two files and a step outside, of which not everything came about or could be checked. */
const short = new Telling("went_short", "Notice of the road works", "Write a notice for the residents and one for the shops, and send the first.", "2026-12-14T08:00:00Z")
  .assumes("What about people who are away?", "They only get the notice at the door.")
  .disagreement("When the works on Harle Road begin.", "4 January", "11 January")
  .settles("The later plan replaces the earlier one.")
  .getsStuck(4, "The council’s page did not open.")
  .after(12)
  .writes("Residents.md", "# Road works\n\nHarle Road is closed from 11 January.")
  .writes("Shops.md", "# Road works\n\nDeliveries go through Mill Lane.")
  .checks({ "It names a number to ring": ["failed", "No number to ring."], "Every resident can read it": ["could_not_run", "Nobody could be asked."] }, 1, false, "Shops.md")
  .after(3)
  .writes("Shops.md", "# Road works\n\nDeliveries go through Mill Lane. Ring 0113 496 0204.")
  .checks({ "It names a number to ring": "passed", "Every resident can read it": ["could_not_run", "Nobody could be asked."] }, 6, false, "Shops.md")
  .after(1)
  .writes("Residents.md", "# Road works\n\nHarle Road is closed from 11 January to 2 March.")
  .does(["Send the notice to the residents"], 30, "failed", ME, "The mail server refused the address.")
  .ends("partial", "Partial: the notice was not sent")
  .done();

/** Asked, and answered in one go. */
const answer = new Telling("went_answer", "Notice for the lease", "When can we leave the depot at Ferrow Lane?", "2026-12-30T09:00:00Z").writes("answer.md", "On 24 June 2028.").checks({ "The question is answered": "passed" }).ends("complete", "On 24 June 2028.").done();

export const courses: readonly JobFixture[] = [now, answer, kinds, research, talk(), letters, turns, short, weekly()];
