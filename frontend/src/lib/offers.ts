import type { Line } from "./brief";
import { requestOf } from "./brief";
import type { PasteKind } from "./paste";
import { kindOf } from "./paste";
import type { Handed } from "./uses";
import { pointsBothWays } from "./uses";

// The one thing a new job may offer to settle before it starts. It never has to be settled.

export type Offer<Item extends Handed> = { kind: "deck"; item: Item } | { kind: "lines"; what: PasteKind };

/** Fewer lines than this are read by a person as fast as an offer. */
const MANY = 10;
const PASTED = new Set<PasteKind>(["code", "diff", "trace", "log", "table", "json"]);

/** `open` are the items whose use nobody has chosen, `beside` is everything that is handed over. */
export function offerFor<Item extends Handed>(open: readonly Item[], beside: readonly Handed[], lines: readonly Line[], keptAsText: boolean): Offer<Item> | null {
  const request = requestOf(lines);
  const item = open.find((each) => pointsBothWays(each, request, beside));
  if (item) return { kind: "deck", item };
  if (keptAsText || lines.length < MANY) return null;
  const what = kindOf(request);
  return PASTED.has(what) ? { kind: "lines", what } : null;
}
