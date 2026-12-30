import type { Permission, Verb } from "@/api/contract";
import { useSettings } from "@/api/setup";
import { BlankChoice, BlankText } from "@/components/Blank";
import { isDefault, usuallyAllowed } from "@/lib/limits";
import { formatMoney, readMoney } from "@/lib/money";
import { duration, future } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { permissionWords, verbWords } from "@/lib/words";
import { useProof } from "../proof";
import { useLimitEdits } from "./useLimitEdits";

// Limits as they are printed, editable in place. Someone who may not change them reads plain words.

export function MoneyLimit() {
  const { limits } = useProof().job;
  const { editable, set } = useLimitEdits();
  const ceiling = useSettings().data?.organisation.max_job_usd ?? null;
  const shown = limits.budget_usd === null ? "" : formatMoney(limits.budget_usd);
  if (!editable) return <strong>{shown || "no set amount"}</strong>;
  return (
    <BlankText
      label="Spending limit in dollars"
      value={shown}
      placeholder="no set amount"
      set={!isDefault("budget_usd", limits)}
      inputMode="decimal"
      read={(text) => {
        const amount = readMoney(text);
        if (amount === null) return { problem: "Write an amount, such as 12.00." };
        if (ceiling !== null && Number(amount) > Number(ceiling)) {
          return { problem: `Your organisation allows at most ${formatMoney(ceiling)}.` };
        }
        return { value: amount };
      }}
      onChange={(amount) => set({ budget_usd: amount })}
    />
  );
}

export const workingWords = (minutes: number | null) => (minutes === null ? "as long as it takes" : duration(minutes * 60));

export function WorkingLimit() {
  const { limits } = useProof().job;
  const { editable, set } = useLimitEdits();
  const { working_minutes: minutes } = limits;
  if (!editable) return <strong>{workingWords(minutes)}</strong>;
  const offered = [...new Set([30, 60, 120, 180, 240, 480, ...(minutes === null ? [] : [minutes])])].toSorted((a, b) => a - b);
  return (
    <BlankChoice
      label="Working time"
      value={String(minutes)}
      set={!isDefault("working_minutes", limits)}
      options={[...offered.map((each) => ({ value: String(each), label: workingWords(each) })), ...(minutes === null ? [{ value: "null", label: workingWords(null) }] : [])]}
      onChange={(choice) => set({ working_minutes: Number(choice) })}
    />
  );
}

export function Deadline() {
  const { limits } = useProof().job;
  const { editable, set } = useLimitEdits();
  const now = useNow();
  const { deadline_at: deadline } = limits;
  const words = deadline === null ? "no deadline" : future(deadline, now);
  if (!editable) return <strong>{words}</strong>;
  const days = [
    { value: "", label: "no deadline" },
    ...(deadline ? [{ value: deadline, label: words }] : []),
    ...[at(now, 0, 17), at(now, 1, 9), at(now, 7, 12)]
      .filter((moment) => Date.parse(moment) > now && moment !== deadline)
      .map((moment) => ({ value: moment, label: future(moment, now) })),
  ];
  return (
    <BlankChoice
      label="Deadline"
      value={deadline ?? ""}
      set={!isDefault("deadline_at", limits)}
      options={days}
      onChange={(moment) => set({ deadline_at: moment || null })}
    />
  );
}

function at(now: number, days: number, hour: number): string {
  const date = new Date(now);
  date.setDate(date.getDate() + days);
  date.setHours(hour, 0, 0, 0);
  return date.toISOString();
}

/** A job may ask more often than the defaults or do less, never more. The server holds it to that. */
export function PermissionLimit({ verb }: { verb: Verb }) {
  const { limits } = useProof().job;
  const { editable, set } = useLimitEdits();
  const settings = useSettings().data;
  const current = limits.permissions[verb] ?? "ask";
  const usual = settings ? usuallyAllowed(settings.organisation, settings.defaults)[verb] : current;
  if (!editable) return <strong>{permissionWords[current]}</strong>;
  const order: Permission[] = ["allow", "ask", "deny"];
  const offered = order.filter((each) => order.indexOf(each) >= order.indexOf(usual) || each === current);
  return (
    <BlankChoice
      label={`Whether Dobby may ${verbWords[verb]}`}
      value={current}
      set={current !== usual}
      options={offered.map((each) => ({ value: each, label: permissionWords[each] }))}
      onChange={(choice) => set({ permissions: { [verb]: choice } })}
    />
  );
}
