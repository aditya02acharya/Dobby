import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useGateways, useRecognise, useSaveGateway } from "@/api/setup";
import type { Draft } from "./draft";
import { choose, draftOf, emptyDraft, fill, isKept, nameOf, named, problemsOf, writeOf } from "./draft";
import type { Entered } from "./paste";
import { takeApart } from "./paste";
import type { Heard } from "./heard";
import { hear } from "./heard";

export interface ProviderOptions {
  presets: readonly GatewayPreset[];
  /** One that is stored already, to change or to correct. */
  stored?: Gateway | undefined;
  onConnected: (gateway: Gateway) => void;
}

/** A gateway while it is entered: from what was pasted, through what is missing, to the answer of the test. */
export function useProvider({ presets, stored: before, onConnected }: ProviderOptions) {
  const save = useSaveGateway();
  const recognise = useRecognise();
  const others = useGateways().data ?? [];
  // One that did not answer is stored all the same. It is corrected in place, not added twice.
  const [stored, setStored] = useState(before);
  const [draft, setDraft] = useState<Draft>(() => (before ? draftOf(before, presets) : emptyDraft));
  const [heard, setHeard] = useState<Heard | null>(null);
  const [tried, setTried] = useState(false);

  const preset = named(presets, draft.preset);
  const problems = preset ? problemsOf(draft, preset, stored) : {};
  const taken = others.filter((each) => each.id !== stored?.id).map((each) => each.name);

  return {
    presets,
    preset,
    draft,
    stored,
    heard,
    /** Problems show once the person has tried to go on. */
    problems: tried ? problems : {},
    name: preset ? nameOf(draft, preset, taken) : "",
    kept: preset !== undefined && isKept(draft, preset, stored),
    reading: recognise.isPending,
    testing: save.isPending,
    /** Why it was not stored, or why it does not work. */
    failure: save.isPending ? null : (save.error?.message ?? (stored?.status === "error" ? stored.status_detail : null)),

    read: async (text: string) => {
      const pasted = takeApart(text);
      save.reset();
      setTried(false);
      const guess = pasted.clue === "" ? null : await recognise.mutateAsync(pasted.clue).catch(() => null);
      const next = fill(draft, pasted, guess, presets);
      setDraft(next);
      setHeard(hear(pasted, next.entered, guess, named(presets, next.preset)));
    },
    /** Back to the empty field. What was pasted is dropped. */
    startAgain: () => {
      save.reset();
      recognise.reset();
      setTried(false);
      setHeard(null);
      setDraft(emptyDraft);
    },
    choose: (key: string) => {
      setTried(false);
      setDraft((now) => choose(now, key, presets));
    },
    change: (part: Partial<Draft>) => setDraft((now) => ({ ...now, ...part })),
    enter: (part: Partial<Entered>) => setDraft((now) => ({ ...now, entered: { ...now.entered, ...part } })),
    submit: () => {
      setTried(true);
      if (!preset || save.isPending || Object.keys(problems).length > 0) return;
      const gateway = writeOf(draft, preset, nameOf(draft, preset, taken));
      afterwards(save.mutateAsync({ ...(stored && { id: stored.id }), gateway }), (answer) => {
        setStored(answer);
        setTried(false);
        setHeard(null);
        setDraft(draftOf(answer, presets)); // the server has the secrets now, and the page forgets them
        if (answer.status === "ok") onConnected(answer);
      });
    },
  };
}

export type Provider = ReturnType<typeof useProvider>;
