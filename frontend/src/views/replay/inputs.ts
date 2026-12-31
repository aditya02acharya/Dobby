import type { CommandKind, JobDetail, TraceEvent } from "@/api/contract";
import { commandWords } from "@/lib/words";

// What came into a job, as the record has it: words of people, material, what Dobby assumed or ran
// into. One event is at most one of them. What was read is gathered in `stages.ts`, because it
// takes many events.

export interface Reader {
  strand: string;
  /** Empty for Dobby itself, which reads without having been given a part. */
  title: string;
  seq: number;
  sources: string[];
  /** What it does now. Empty once it has ended. */
  doing: string;
  gaveUp: boolean;
}

/** What was read for the same version. `sources` are all of them; the readers have those that the record gives to somebody. */
export interface Reading {
  kind: "read";
  seq: number;
  at: string;
  sources: string[];
  readers: Reader[];
}

export type Input = Reading | ({ seq: number; at: string } & (
  | { kind: "asked"; who: string; text: string }
  | { kind: "said"; who: string; text: string; command: string; heard: Heard | null; takenBack: { who: string; at: string } | null }
  /** A run of standing work: the words are a person's, and nobody said them on this day. */
  | { kind: "run"; text: string }
  | { kind: "answered"; who: string; text: string; question: string }
  /** `unanswered`: it was asked, the round ended, and there was not even a guess to go by. */
  | { kind: "assumed" | "open" | "unanswered"; text: string; question: string }
  | { kind: "material"; who: string; names: string[] }
  /** `settled`: how it was decided. Empty while it is not. */
  | { kind: "disagreement"; text: string; values: string[]; settled: string }
  | { kind: "sawItFail" }
  | { kind: "stuck" }
  /** Anything else a person did, in the sentence of its entry. */
  | { kind: "other"; who: string }
));

/** An instruction that went to assistants who are still at work, and how many of them have read it. */
export interface Heard {
  told: number;
  read: number;
}

/** `the next run` ends a run of standing work that is still going when the next one is due. */
const ENGINE = new Set(["agent", "engine", "system", "reviewer", "worker", "gateway", "the next run", ""]);
export const isPerson = (actor: string): boolean => !ENGINE.has(actor);

/** The round that began with these words. */
export const opensRound = (command: { id: string } | undefined, job: JobDetail) => (command ? job.rounds.find((each) => each.command_id === command.id) : undefined);

/** What a person did that is told in words of its own, or belongs to something that is. */
const TOLD_ELSEWHERE = /^(job\.|round\.(opened|closed)|command\.|question\.|action\.|deliverable\.version|material\.|brief\.read|check\.|outcome|verdict|kept\.|standing\.|strand\.)/;

/** Null also where the record has no words for it: a label alone would say nothing. */
export function inputOf({ seq, at, type, actor, data }: TraceEvent, job: JobDetail): Input | null {
  const text = (key: string) => (typeof data[key] === "string" ? data[key] : "");
  const command = job.commands.find((each) => each.id === data["command_id"]);
  const question = job.questions.find((each) => each.id === data["question_id"]);
  switch (type) {
    case "job.created":
      return data["standing_id"] ? { kind: "run", seq, at, text: job.request } : { kind: "asked", seq, at, who: actor, text: job.request };
    case "command.received": {
      // A pause is drawn as one.
      if (!isPerson(actor) || text("kind") === "pause" || text("kind") === "resume") return null;
      if (opensRound(command, job)) return command?.text ? { kind: "asked", seq, at, who: actor, text: command.text } : null;
      const words = command?.text || commandWords[text("kind") as CommandKind];
      return words ? { kind: "said", seq, at, who: actor, text: words, command: text("command_id"), heard: null, takenBack: command?.standing === "withdrawn" ? { who: "", at } : null } : null;
    }
    case "material.added": {
      const letters = Array.isArray(data["letters"]) ? data["letters"].map(String) : [text("letter")];
      const names = letters.flatMap((letter) => job.materials.find((each) => each.letter === letter)?.name ?? []);
      return names.length > 0 ? { kind: "material", seq, at, who: actor, names } : null;
    }
    case "question.asked":
      // One that was answered is told where the answer came.
      if (question?.answer) return null;
      return { kind: data["asked"] ? "open" : "assumed", seq, at, question: text("text") || (question?.text ?? ""), text: question?.assumption ?? "" };
    case "question.answered":
      return question?.answer ? { kind: "answered", seq, at, who: actor, question: question.text, text: question.answer } : null;
    case "conflict.found": {
      // Settling it is an entry of its own, about what already stands there.
      if (data["resolved"]) return null;
      const conflict = job.conflicts.find((each) => each.id === data["conflict_id"]);
      return conflict ? { kind: "disagreement", seq, at, text: conflict.summary, values: conflict.positions.map((each) => each.value), settled: conflict.resolved ? conflict.resolution : "" } : null;
    }
    case "reproduced":
      return data["failed"] ? { kind: "sawItFail", seq, at } : null;
    case "stall.entered":
      return { kind: "stuck", seq, at };
    case "brief.changed":
      // What an answer changed in the brief is told by the answer.
      return isPerson(actor) && !(Array.isArray(data["changes"]) && data["changes"].includes("changed by an answer")) ? { kind: "other", seq, at, who: actor } : null;
    default:
      return isPerson(actor) && !TOLD_ELSEWHERE.test(type) ? { kind: "other", seq, at, who: actor } : null;
  }
}
