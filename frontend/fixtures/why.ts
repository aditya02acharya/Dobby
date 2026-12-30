import type { Claim, JobDetail, Why, WhyRest } from "../src/api/contract.ts";
import { traceOf } from "./history.ts";
import { Refusal } from "./refusal.ts";

// Why something is so, put together from the records of a job as the server does.

const rest = (text: string, more: Partial<WhyRest> = {}): WhyRest => ({ text, source_id: null, evidence_id: null, ref: "", guess: false, ...more });
const costs: Record<string, string> = { cost: "It changes what this costs.", little: "Only a detail changes.", recipient: "It changes who gets this.", result: "The result changes." };
const modelName = (id: string) => id.split("/").at(-1)!.replaceAll("-", " ").replace(/^./, (letter) => letter.toUpperCase());

export function whyOf(job: JobDetail, ref: string): Why {
  const [, letter = "", number = ""] = /^([clp])(\d+)$/.exec(ref) ?? [];
  const event = /^e(\d+)$/.exec(ref)?.[1];
  const nothing: Omit<Why, "title" | "by" | "checked"> = { at: null, event_seq: event ? Number(event) : null, rests_on: [], if_wrong: "", open_ref: "" };
  const claim = letter === "c" && job.claims.find((each) => each.number === Number(number));
  if (claim) return whyClaim(job, claim);
  const line = letter === "l" && job.brief.clauses.find((each) => each.number === Number(number));
  if (line) {
    const checks = job.checks.filter((each) => each.clause_id === line.id);
    if (line.origin === "kept") {
      const by = line.kept_by ? `${line.kept_by}'s preferences` : "Kept for everybody's jobs";
      return { ...nothing, title: line.text, by, checked: "No check covers this line." };
    }
    const read = line.origin !== "assumed";
    return {
      ...nothing,
      title: line.text,
      by: read ? job.requested_by : "Dobby assumed it",
      at: job.created_at,
      rests_on: read ? [rest(`“${line.words || job.request.split("\n")[0]}”`)] : line.why ? [rest(line.why, { guess: true })] : [],
      checked: checks.length > 0 ? checks.map((each) => each.name).join(". ") : "No check covers this line.",
      if_wrong: costs[line.changes ?? ""] ?? "",
    };
  }
  const guess = [...(job.outcome?.guesses ?? job.guesses)].find((each) => each.ref === ref);
  if (guess) return { ...nothing, title: guess.text, by: "Dobby assumed it", rests_on: guess.why ? [rest(guess.why, { guess: true })] : [], checked: "Nobody has confirmed it.", if_wrong: costs[guess.changes] ?? "" };
  const check = job.checks.find((each) => each.id === ref);
  if (check) {
    const by = check.method === "review" ? modelName(check.reviewer || job.review_model) : "A program";
    const failed = check.status === "failed" || check.status === "could_not_run";
    return {
      ...nothing,
      title: check.name,
      by,
      at: check.ran_at,
      rests_on: check.summary ? [rest(check.summary)] : [],
      checked: check.attempts > 1 ? `${check.attempts} times` : check.attempts === 1 ? "Once" : "Not yet",
      if_wrong: failed ? "The line of the brief it belongs to is not met." : "",
    };
  }
  const action = job.actions.find((each) => each.id === ref);
  if (action) return { ...nothing, title: action.title, by: action.decided_by ?? "Dobby", at: action.decided_at ?? action.proposed_at, rests_on: action.reason ? [rest(action.reason)] : [], checked: action.receipt || "It has not happened.", if_wrong: action.reversible ? "" : "It cannot be taken back.", open_ref: action.id };
  const happened = traceOf(job).find((each) => String(each.seq) === event);
  if (happened) {
    const { data, type, at, seq } = happened;
    const question = job.questions.find((each) => each.id === data["question_id"]);
    const about = type.startsWith("claim.") ? `c${String(data["number"])}` : [data["check_id"], data["action_id"]].find((id) => typeof id === "string") ?? "";
    const by = ["agent", "reviewer"].includes(happened.actor) ? `Dobby, with ${modelName(job.model)}` : happened.actor;
    if (about !== "") return { ...whyOf(job, about), at, event_seq: seq };
    return { ...nothing, title: "", by, at, event_seq: seq, rests_on: question?.why ? [rest(question.why, { guess: question.answer === null })] : [], checked: "Nobody has checked it.", if_wrong: question ? (costs[question.changes] ?? "") : "" };
  }
  throw new Refusal(404, "not_found", "This is not in the job any more.");
}

function whyClaim(job: JobDetail, claim: Claim): Why {
  const reviewer = claim.evidence.find((each) => each.support !== "not_judged")?.reviewer;
  const inputs = claim.inputs.flatMap((number) => job.claims.find((each) => each.number === number) ?? []);
  return {
    title: claim.text,
    by: modelName(job.model),
    at: job.created_at,
    event_seq: null,
    rests_on: [
      ...claim.evidence.map((each) => rest(each.quote, { source_id: each.source_id, evidence_id: each.id })),
      ...(claim.working ? [rest(claim.working)] : []),
      ...inputs.map((each) => rest(each.text, { ref: `c${each.number}` })),
    ],
    checked: reviewer ? `${modelName(reviewer)} compared it with the passage.` : job.outcome ? "Nobody has judged it." : "Not judged yet.",
    if_wrong: "",
    open_ref: "",
  };
}
