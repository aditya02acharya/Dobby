import { Link } from "@tanstack/react-router";
import { afterwards } from "@/api/afterwards";
import { useResolveAction } from "@/api/jobs";
import { phrase } from "@/lib/words";
import { Ask } from "@/views/job/digest/Ask";
import { itHappened, leaveItOpen } from "@/views/job/digest/answers";
import type { NeedProps } from "./Needs";

/** Something was done and nobody can say whether it arrived. Doing it again could do it twice. */
export function UnknownNeed({ item, onSettled }: NeedProps) {
  const resolve = useResolveAction(item.job_id ?? "");
  const { action, job_id: job } = item;
  if (!action || job === null) return null;
  return (
    <Ask
      ask={{ id: action.id, look_for: `${phrase(action.title)}. ${item.detail}`.trim(), answers: [...itHappened] }}
      busy={resolve.isPending}
      error={resolve.error}
      ownWords={false}
      onAnswer={({ answer }) =>
        afterwards(resolve.mutateAsync({ actionId: action.id, happened: answer === 0 }), () =>
          onSettled(answer === 0 ? "You said that it happened. Dobby will not do it again." : "You said that it did not happen."),
        )
      }
      under={
        <>
          <Link to="/jobs/$id/approve/$actionId" params={{ id: job, actionId: action.id }}>
            {action.tool === "email" ? "See the email" : "See what it was"}
          </Link>
          <span className="quiet">{leaveItOpen}</span>
        </>
      }
    />
  );
}
