import type { ReactNode } from "react";
import { createContext, use, useCallback, useEffect, useMemo, useState } from "react";
import type { Ask, Digest, ReadyAnswer, Spot } from "@/api/contract";
import type { SpotLook } from "@/components/ManuscriptSpots";
import { useProof } from "../proof";
import { nothingChosen } from "../rounds/Rounds";
import { digestOf } from "./plain";
import { addressOf, bringIntoView, looksOf } from "./spots";

// Which question is on the page. The block above the work, the marks in it, the brief and the right
// column all follow from it, so it is held in one place.

export interface Deciding {
  digest: Digest;
  isPlain: boolean;
  /** Nobody has answered these. */
  open: readonly Ask[];
  /** Answered, and Dobby has not begun with it. */
  decided: readonly Ask[];
  /** The question above the work. */
  at: Ask | null;
  /** There is something for Dobby to do, whether or not a question stands before it. */
  hasList: boolean;
  /** To a question by its id, or to the list of what Dobby still has to do. */
  turnTo: (turn: string) => void;
  /** Counts the turns, for whatever has to be brought into view after one. */
  turns: number;
  /** The one after this, once it is answered or passed. */
  after: (ask: Ask) => string;
  point: (answer: ReadyAnswer | null) => void;
  looks: ReadonlyMap<string, SpotLook>;
  /** The key of the place that somebody asked to see last. */
  went: string | null;
  show: (key: string, spot: Spot) => void;
}

const LIST = "list";
const Context = createContext<Deciding | null>(null);

export function useDeciding(): Deciding {
  const deciding = use(Context);
  if (!deciding) throw new Error("This is only drawn inside a job");
  return deciding;
}

export function DecidingProvider({ children }: { children: ReactNode }) {
  const { job, ended, earlier, go } = useProof();
  const { digest, isPlain } = useMemo(() => digestOf(job), [job]);
  const [turn, setTurn] = useState<string | null>(null);
  const [turns, setTurns] = useState(0);
  const [pointed, setPointed] = useState<ReadyAnswer | null>(null);
  const [went, setWent] = useState<{ key: string } | null>(null);

  const isAsking = ended && earlier === null;
  const open = useMemo(() => (isAsking ? digest.asks.filter(({ given }) => given === null) : []), [digest, isAsking]);
  const decided = useMemo(() => (isAsking ? digest.asks.filter(({ given }) => given !== null && given.command_id === null) : []), [digest, isAsking]);
  const hasList = digest.still_to_do.length > 0 || decided.some((ask) => decidedWords(ask) !== "");
  const at = turn === LIST && hasList ? null : (open.find(({ id }) => id === turn) ?? open[0] ?? null);

  const turnTo = useCallback(
    (next: string) => {
      setTurn(next);
      setTurns((times) => times + 1);
      setPointed(null);
      setWent(null);
      // The file that the next question is about comes onto the sheet.
      go(nothingChosen);
    },
    [go],
  );
  const after = useCallback(
    (ask: Ask) => {
      const later = open.slice(open.indexOf(ask) + 1);
      return later[0]?.id ?? (hasList ? LIST : (open.find((each) => each !== ask)?.id ?? LIST));
    },
    [open, hasList],
  );
  const show = useCallback(
    (key: string, spot: Spot) => {
      go(addressOf(spot));
      setWent({ key });
    },
    [go],
  );
  useEffect(() => (went ? bringIntoView(went.key) : undefined), [went]);

  const looks = useMemo(() => looksOf(digest, { at, pointed, went: went?.key ?? null }), [digest, at, pointed, went]);
  const value = useMemo<Deciding>(
    () => ({ digest, isPlain, open, decided, at, hasList, turnTo, turns, after, point: setPointed, looks, went: went?.key ?? null, show }),
    [digest, isPlain, open, decided, at, hasList, turnTo, turns, after, looks, went, show],
  );
  return <Context value={value}>{children}</Context>;
}

export const toList = LIST;

/** What Dobby will do because of an answer. Nothing where the answer leaves all as it is. */
export function decidedWords({ answers, given }: Ask): string {
  if (!given) return "";
  const chosen = given.answer === null ? undefined : answers[given.answer];
  if (chosen && chosen.act !== "change" && chosen.act !== "hand_over" && chosen.act !== "propose") return "";
  const own = [given.words && `“${given.words}”`, ...given.files].filter(Boolean).join(", ");
  return [chosen ? chosen.does || chosen.follows : "Follow your words:", own].filter(Boolean).join(" ");
}
