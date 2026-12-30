import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { JobDetail, LimitsInput } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useDesk } from "@/api/desk";
import { useChangeLimits, useJob } from "@/api/jobs";
import { useSettings } from "@/api/setup";
import { BlankText } from "@/components/Blank";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import { formatMoney, readMoney } from "@/lib/money";
import { duration } from "@/lib/time";
import { largerBudget, longerWork, reachedLimit } from "./limit";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

export function LimitNeed({ item, onSettled }: NeedProps) {
  const job = useJob(item.job_id ?? "").data;
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      {job && <Choice job={job} suggested={item.suggested_limit_usd} onSettled={onSettled} />}
    </>
  );
}

function Choice({ job, suggested, onSettled }: { job: JobDetail; suggested: string | null; onSettled: NeedProps["onSettled"] }) {
  const change = useChangeLimits(job.id);
  const command = useSendCommand(job.id);
  const desk = useDesk().data;
  const most = useSettings().data?.organisation.max_job_usd ?? null;
  const dayIsSpent = desk !== undefined && desk.day_limit_usd !== null && Number(desk.day_spent_usd) >= Number(desk.day_limit_usd);
  const reached = reachedLimit(job, dayIsSpent);
  const [chosen, setChosen] = useState<string | null>(null);
  const budget = chosen ?? largerBudget(job, suggested, most);
  const minutes = longerWork(job);
  const busy = change.isPending || command.isPending;
  const error = change.error ?? command.error;

  const allow = (limits: LimitsInput, words: string) => afterwards(change.mutateAsync(limits), () => onSettled(words));

  return (
    <>
      <p>
        {`It has spent ${formatMoney(job.spend.spent_usd)}${job.spend.limit_usd === null ? "" : ` of ${formatMoney(job.spend.limit_usd)}`} and worked for ${duration(job.time.working_seconds)}. `}
        {reached === "money" && (
          <>
            It could spend up to{" "}
            <BlankText
              label="New spending limit in dollars"
              value={formatMoney(budget)}
              set={chosen !== null}
              inputMode="decimal"
              read={(text) => {
                const amount = readMoney(text);
                return amount === null ? { problem: "Write an amount, such as 12.00." } : { value: amount };
              }}
              onChange={setChosen}
            />
            .
          </>
        )}
        {reached === "day" && (
          <>
            Everything allowed for today is spent, so it can go on tomorrow. An owner can{" "}
            <Link to="/setup" search={{ part: "limits" }}>
              allow more for each day
            </Link>
            .
          </>
        )}
      </p>
      <div className={styles.acts}>
        {reached === "money" && (
          <Button busy={busy} onClick={() => allow({ budget_usd: budget }, `It may now spend up to ${formatMoney(budget)}, and goes on.`)}>
            {`Raise its limit to ${formatMoney(budget)}`}
          </Button>
        )}
        {reached === "time" && (
          <Button busy={busy} onClick={() => allow({ working_minutes: minutes }, `It may now work for ${duration(minutes * 60)}, and goes on.`)}>
            {`Let it work for ${duration(minutes * 60)} in all`}
          </Button>
        )}
        <Button
          busy={busy}
          onClick={() => afterwards(command.mutateAsync({ kind: "finish", text: "" }), () => onSettled("It finishes with what it has, and says what is missing."))}
        >
          Finish with what it has
        </Button>
      </div>
      {error && <Problem error={error} />}
    </>
  );
}
