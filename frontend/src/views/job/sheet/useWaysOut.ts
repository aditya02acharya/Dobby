import { useCallback, useEffect, useState } from "react";
import type { Claim } from "@/api/contract";
import { useSiteLinks } from "@/api/deliverables";
import { leave } from "@/lib/leaving";
import type { FromPage } from "@/lib/pointing";
import { answerTo } from "@/lib/pointing";
import { Presses } from "@/lib/pressing";
import { useProof } from "../proof";

/** In milliseconds. The browser counts a press before the page under it hears of it, so one that nobody told of may have been here. Shorter than a page waits for an answer before it shows a source itself. */
const UNTIL_HEARD = 200;

interface WaysOut {
  /** Does what the page asks for, once for each press, and tells it whether it was done. */
  hear: (message: FromPage, page: Window) => void;
  /** What was not done, although somebody pressed for it. */
  refused: string | null;
}

/** The frame of a page may open, save and copy nothing. This does it, if a person has just pressed something there. */
export function useWaysOut(deliverable: string, version: number, claims: readonly Claim[], isCovering: boolean): WaysOut {
  const { job, go, open } = useProof();
  const { data: links, refetch } = useSiteLinks(job.id, deliverable, version);
  const [refused, setRefused] = useState<{ version: number; text: string } | null>(null);
  const [presses] = useState(() => new Presses());

  useEffect(() => {
    const here = (event: Event) => event.isTrusted && presses.here(performance.now());
    for (const type of ["pointerdown", "pointerup", "keydown"]) addEventListener(type, here, true);
    return () => {
      for (const type of ["pointerdown", "pointerup", "keydown"]) removeEventListener(type, here, true);
    };
  }, [presses]);

  const hear = useCallback(
    (message: FromPage, page: Window) => {
      const now = performance.now();
      if (message.kind === "opened") presses.opened(version, message.key);
      if (message.kind === "pressed") {
        presses.inFrame(message.key, now);
        setRefused(null); // whoever goes on has read it
      }
      if (message.kind !== "wants") return;
      const { wanted, id } = message;
      // A frame without an origin of its own can only be reached with "*". Nothing in this is secret.
      const answer = (done: boolean) => page.postMessage(answerTo(wanted.kind, id, done), "*");
      const wasTold = presses.isTold(now);
      // A press that came while this waited belongs to what the page asks after it.
      const isPressed = () => presses.isTold(performance.now()) === wasTold && presses.use(isActive(), performance.now());
      const act = () => {
        if (wanted.kind === "claim") {
          const claim = wanted.numbers.find((number) => claims.some((each) => each.number === number));
          // A page that covers the job shows its source itself, as it does whenever nobody answers.
          if (claim === undefined || isCovering || !isPressed()) return;
          go({ claim, check: undefined });
          open("evidence");
          answer(true);
        } else if (isPressed()) {
          // The list may still be on its way, or have failed.
          const inFile = async () => links ?? (await refetch({ cancelRefetch: false })).data;
          void leave(wanted, inFile).then((problem) => {
            setRefused(problem === null ? null : { version, text: problem });
            answer(problem === null);
          });
        } else answer(false);
      };
      if (wasTold) act();
      else setTimeout(act, UNTIL_HEARD);
    },
    [presses, version, claims, isCovering, links, refetch, go, open],
  );
  return { hear, refused: refused?.version === version ? refused.text : null };
}

/** Whether the browser saw a press, here or in a frame. No page can bring this about. */
const isActive = () => navigator.userActivation.isActive;
