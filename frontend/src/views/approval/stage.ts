import type { Action, ActionStatus, JobDetail, Person } from "@/api/contract";
import { pastAfterVerb } from "@/lib/time";
import type { Effect } from "./effect";

// The one place that knows what each status means for the page. Every column reads its words and
// marks from the stage, so that none can still be asking when another already says that it was sent.

export interface Stage {
  /** Who acts next: a person decides, a person settles what nobody knows, or nobody. */
  asks: "decision" | "settling" | "nothing";
  /** One line at the top: where the content stands. Nothing while it is asked about, because the question says it. */
  now: string;
  /** Crop marks go round what will leave, may have left or has left. */
  crop: { marks: "proposed" | "approved"; words: string } | null;
  termsHeading: string;
  whyHeading: string;
  /** What the limits did, when they and not a person decided. The limits of today may say something else. */
  rule: string | null;
  sentTab: string;
  /** What became of it, once there is nothing to decide. */
  outcome: { said: string; more: string[] } | null;
}

/** The name the server records when no person had to decide. */
const BY_LIMITS = "your limits";

export function who(name: string | null, me: string | undefined): string {
  if (name === null) return "Someone";
  return name === me ? "You" : name;
}

export interface Around {
  effect: Effect;
  me: string | undefined;
  now: number;
  /** A later version that took this one's place. */
  successor: Action | undefined;
  job: Pick<JobDetail, "status">;
}

export function stageOf(action: Action, around: Around): Stage {
  const { effect, me, now } = around;
  const byLimits = action.decided_by === BY_LIMITS;
  const decided = action.decided_at ? pastAfterVerb(action.decided_at, now) : "";
  const decider = who(action.decided_by, me);
  const approval = byLimits ? "Your limits allowed this without asking." : `${decider} approved this ${decided}.`;
  const settled = {
    termsHeading: byLimits ? "What was allowed" : "What was agreed",
    whyHeading: byLimits ? "Why nobody was asked" : "Why it had to ask",
    rule: byLimits ? "The limits of the job allowed this when Dobby proposed it." : null,
    sentTab: "Exactly as approved",
  };
  const approved = {
    marks: byLimits ? "proposed" : "approved",
    words: byLimits ? "Allowed by your limits, exactly as shown." : "Approved exactly as shown.",
  } as const;
  const notDone = { ...settled, asks: "nothing" as const, crop: null, termsHeading: "What was proposed", sentTab: "Exactly as proposed" };

  const stages: Record<ActionStatus, () => Stage> = {
    proposed: () => ({
      asks: "decision",
      now: "",
      crop: { marks: "proposed", words: "Not approved yet. This is exactly what would leave." },
      termsHeading: "What you would be agreeing to",
      whyHeading: "Why it has to ask",
      rule: null,
      sentTab: "Exactly as sent",
      outcome: null,
    }),
    approved: () => ({
      ...settled,
      asks: "nothing",
      now: `Approved, not yet ${effect.done}.`,
      crop: approved,
      outcome: {
        said: approval,
        more: [
          around.job.status === "paused"
            ? "The job is paused, so it waits until you resume the job."
            : `It will be ${effect.done} once, exactly as shown.`,
        ],
      },
    }),
    executing: () => ({
      ...settled,
      asks: "nothing",
      now: effect.doing,
      crop: approved,
      outcome: { said: approval, more: [`${effect.doing} It happens once and is not repeated.`] },
    }),
    confirmed: () => ({
      ...settled,
      asks: "nothing",
      now: `${capital(effect.done)} once, and confirmed.`,
      crop: approved,
      sentTab: "Exactly as sent",
      outcome: { said: `${capital(effect.done)} once, and confirmed.`, more: [approval, ...record(action)] },
    }),
    unknown: () => ({
      ...settled,
      asks: "settling",
      now: "",
      crop: approved,
      outcome: null,
    }),
    failed: () => ({
      ...notDone,
      termsHeading: "What was agreed",
      sentTab: "Exactly as approved",
      now: `It did not happen. ${effect.nothing}`,
      outcome: { said: `It did not happen. ${effect.nothing}`, more: [`${approval} That approval is used up: Dobby has to ask before it tries again.`, ...record(action)] },
    }),
    denied: () => ({
      ...notDone,
      now: effect.nothing,
      ...(byLimits && { whyHeading: "Why it was not allowed", rule: action.guidance }),
      outcome: byLimits
        ? { said: `Your limits do not allow this. ${effect.nothing}`, more: ["Nobody was asked. An owner can change the limits in Setup."] }
        : { said: `${decider} refused this ${decided}. ${effect.nothing}`, more: ["Dobby has been told not to reach the same effect in another way."] },
    }),
    voided: () => ({
      ...notDone,
      now: `No longer valid. ${effect.nothing}`,
      outcome: {
        said: around.successor ? "A newer version took the place of this one." : action.receipt || "This can no longer be decided.",
        more: [effect.nothing, ...(action.decided_by && !byLimits ? [`${approval} That approval ended when it changed.`] : [])],
      },
    }),
    expired: () => ({
      ...notDone,
      now: `Expired. ${effect.nothing}`,
      outcome: {
        said: action.receipt || "The time for this has passed.",
        more: [`${effect.nothing} If it is still needed, Dobby has to ask again.`],
      },
    }),
  };
  return stages[action.status]();
}

const record = (action: Action) => (action.receipt ? [`For the record: ${action.receipt}`] : []);

export function capital(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The server decides who may decide. This spares someone reading everything only to be refused. */
export function mayDecide(person: Person | null, job: Pick<JobDetail, "approvers" | "requested_by">): boolean {
  if (person === null || person.role === "owner") return true;
  return person.role === "approver" && (job.requested_by === person.name || job.approvers.includes(person.name));
}

/** Whoever may decide, or may change the job, may also say what became of an action. */
export function maySettle(person: Person | null, job: Pick<JobDetail, "approvers" | "requested_by">): boolean {
  return mayDecide(person, job) || (person?.role !== "viewer" && person?.name === job.requested_by);
}
