import type { Permission, Verb } from "@/api/contract";
import { formatMoney, readMoney } from "@/lib/money";

const FREEDOM: Record<Permission, number> = { deny: 0, ask: 1, allow: 2 };

/** What a job may still be given when the organisation has set `ceiling`. */
export function within(ceiling: Permission): Permission[] {
  return (["allow", "ask", "deny"] as const).filter((each) => FREEDOM[each] <= FREEDOM[ceiling]);
}

/** The narrower of the two, which is what counts. */
export function narrower(one: Permission, other: Permission): Permission {
  return FREEDOM[one] <= FREEDOM[other] ? one : other;
}

export const VERBS: readonly { verb: Verb; name: string; means: string }[] = [
  { verb: "inspect", name: "Read", means: "Files you gave it, web pages, and what connected systems hold." },
  { verb: "draft", name: "Draft", means: "Write and change its own work, inside Dobby." },
  { verb: "change", name: "Change", means: "Alter something in a connected system." },
  { verb: "share", name: "Share", means: "Send something to somebody, such as an email." },
  { verb: "publish", name: "Publish", means: "Put something where anyone can see it." },
  { verb: "spend", name: "Spend", means: "Commit money. What models cost is not part of this." },
];

type Read = (text: string) => { value: string } | { problem: string };

/** An amount, or nothing for no limit. */
export const readAmount =
  (ceiling: string | null = null): Read =>
  (text) => {
    if (text.trim() === "") return { value: "" };
    const amount = readMoney(text);
    if (amount === null) return { problem: "Write an amount, such as 12.00." };
    if (ceiling !== null && Number(amount) > Number(ceiling)) return { problem: `Your organisation allows at most ${formatMoney(ceiling)}.` };
    return { value: amount };
  };

export const readWhole =
  (least: number, most: number, unit: string, empty = false): Read =>
  (text) => {
    if (empty && text.trim() === "") return { value: "" };
    const number = Number(text.trim());
    return Number.isInteger(number) && number >= least && number <= most
      ? { value: String(number) }
      : { problem: `Write a number of ${unit} from ${least} to ${most.toLocaleString("en-GB")}.` };
  };
