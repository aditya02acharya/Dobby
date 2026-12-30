import type { PromptVersion } from "@/api/contract";
import { list } from "@/lib/words";

/** One set of instructions, with every version that can be put in use. */
export interface Prompt {
  name: string;
  purpose: string;
  /** What Dobby came with. It is always there to go back to. */
  shipped: PromptVersion;
  /** Newest first. */
  others: PromptVersion[];
}

export function promptsOf(versions: readonly PromptVersion[]): Prompt[] {
  return versions
    .filter((each) => each.origin === "shipped")
    .map((shipped) => ({
      name: shipped.name,
      // Written for people who read the files, where a name stands between backticks.
      purpose: shipped.note.replaceAll(/`([^`]+)`/g, "“$1”"),
      shipped,
      others: versions.filter((each) => each.name === shipped.name && each.origin !== "shipped").toReversed(),
    }));
}

export const isChanged = ({ others }: Prompt): boolean => others.some((each) => each.active);

/** What to know about it before opening it. */
export function standingWords(prompt: Prompt): string {
  if (isChanged(prompt)) return `${prompt.name}, changed since Dobby came`;
  return prompt.others.length > 0 ? `${prompt.name}, with other versions` : prompt.name;
}

/** Prompts that describe a tool to a model are many and short, and stand apart. */
export const isTool = ({ name }: Prompt): boolean => name.startsWith("tool.");

/** "In use: version 1.a41f, and version tom-2 with Harrier 9B." */
export function inUseWords(prompt: Prompt, nameOf: (model: string) => string): string {
  const everywhere = prompt.others.find((each) => each.active && each.model === "");
  const only = prompt.others.filter((each) => each.active && each.model !== "").map((each) => `version ${each.version} with ${nameOf(each.model)}`);
  return `In use: ${list([everywhere ? `version ${everywhere.version}` : "the words that Dobby came with", ...only])}.`;
}

const points = (share: number) => Math.round(share * 100);

/** "Scored 81 of 100, against 74 for the words before it, on 60 cases." */
export function scoreWords({ score, baseline_score, cases }: PromptVersion): string | null {
  if (score === null) return null;
  const against = baseline_score === null ? "" : `, against ${points(baseline_score)} for the words before it`;
  return `Scored ${points(score)} of 100${against}, on ${cases} cases.`;
}
