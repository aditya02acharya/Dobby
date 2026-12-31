import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { JobDetail, LimitsInput } from "@/api/contract";
import { useSendCommand } from "@/api/commands";
import { useChangeLimits, useJob } from "@/api/jobs";
import { useSettings } from "@/api/setup";
import { BlankText } from "@/components/Blank";
import { formatMoney, readMoney } from "@/lib/money";
import { duration } from "@/lib/time";
import { Ask } from "@/views/job/digest/Ask";
import { plainAnswer } from "@/views/job/digest/answers";
import type { Reached } from "./limit";
import { largerBudget, longerWork, reachedLimit } from "./limit";
import type { NeedProps } from "./Needs";

export function LimitNeed({ item, onSettled }: NeedProps) {
  const job = useJob(item.job_id ?? "").data;
  return job ? <Choice job={job} detail={item.detail} reached={reachedLimit(job, item.kind)} suggested={item.suggested_limit_usd} onSettled={onSettled} /> : <p>{item.detail}</p>;
}

interface ChoiceProps {
  job: JobDetail;
  detail: string;
  reached: Reached;
  suggested: string | null;
  onSettled: NeedProps["onSettled"];
}

function Choice({ job, detail, reached, suggested, onSettled }: ChoiceProps) {
  const change = useChangeLimits(job.id);
  const command = useSendCommand(job.id);
  const most = useSettings().data?.organisation.max_job_usd ?? null;
  const [chosen, setChosen] = useState<string | null>(null);
  const budget = chosen ?? largerBudget(job, suggested, most);
  const minutes = longerWork(job);

  const allow = (limits: LimitsInput, words: string) => afterwards(change.mutateAsync(limits), () => onSettled(words));
  const finish = () => afterwards(command.mutateAsync({ kind: "finish", text: "" }), () => onSettled("It finishes with what it has, and says what is missing."));

  const more = {
    money: { label: `Go on, for ${formatMoney(Math.max(0, Number(budget) - Number(job.spend.limit_usd ?? job.spend.spent_usd)))} more`, act: () => allow({ budget_usd: budget }, `It may now spend up to ${formatMoney(budget)}, and goes on.`) },
    time: { label: `Go on, for ${duration(minutes * 60 - (job.time.working_limit_seconds ?? job.time.working_seconds))} more`, act: () => allow({ working_minutes: minutes }, `It may now work for ${duration(minutes * 60)}, and goes on.`) },
    day: null,
  }[reached];
  const ways = [
    ...(more ? [{ ...plainAnswer(more.label, "It works on from where it stands."), press: more.act }] : []),
    { ...plainAnswer("Take what is there", "It checks what exists, and says what is missing."), press: finish },
  ];

  return (
    <Ask
      ask={{ id: `limit ${job.id}`, look_for: detail, answers: ways }}
      busy={change.isPending || command.isPending}
      error={change.error ?? command.error}
      ownWords={false}
      onAnswer={({ answer: number }) => ways[number ?? 0]?.press()}
      under={
        <span>
          {`Spent ${formatMoney(job.spend.spent_usd)}${job.spend.limit_usd === null ? "" : ` of ${formatMoney(job.spend.limit_usd)}`}, worked for ${duration(job.time.working_seconds)}.`}
          {reached === "money" && (
            <>
              {" "}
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
              />{" "}
              in all.
            </>
          )}
          {reached === "day" && (
            <>
              {" "}
              It can go on tomorrow. An owner can{" "}
              <Link to="/setup" search={{ part: "limits" }}>
                allow more for each day
              </Link>
              .
            </>
          )}
        </span>
      }
    />
  );
}
