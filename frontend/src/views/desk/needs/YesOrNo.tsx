import { Link } from "@tanstack/react-router";
import { afterwards } from "@/api/afterwards";
import { useResolveAction } from "@/api/jobs";
import { useMemory, useSaveMemory } from "@/api/learning";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/** Something was done and nobody can say whether it arrived. Doing it again could do it twice. */
export function UnknownNeed({ item, onSettled }: NeedProps) {
  const resolve = useResolveAction(item.job_id ?? "");
  const { action, job_id: job } = item;
  if (!action || job === null) return null;
  const say = (happened: boolean) =>
    afterwards(resolve.mutateAsync({ actionId: action.id, happened }), () =>
      onSettled(happened ? "You said that it happened. Dobby will not do it again." : "You said that it did not happen."),
    );
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      <div className={styles.acts}>
        <Button busy={resolve.isPending} onClick={() => say(true)}>
          It happened
        </Button>
        <Button busy={resolve.isPending} onClick={() => say(false)}>
          It did not happen
        </Button>
        <Link to="/jobs/$id/approve/$actionId" params={{ id: job, actionId: action.id }}>
          See what it was
        </Link>
      </div>
      {resolve.error && <Problem error={resolve.error} />}
    </>
  );
}

/** A lesson that proved itself in a trial. Nothing learnt is used before a person says so. */
export function LessonNeed({ item, onSettled }: NeedProps) {
  const memory = useMemory().data?.find((each) => each.id === item.id);
  const save = useSaveMemory();
  const decide = (status: "active" | "retired") => {
    if (!memory) return;
    const { id, kind, text, applies_to, expires_at } = memory;
    afterwards(save.mutateAsync({ id, memory: { kind, text, applies_to, expires_at, status } }), () =>
      onSettled(status === "active" ? "Dobby uses it from now on." : "Dobby will not use it."),
    );
  };
  return (
    <>
      <p>
        {item.detail} {memory?.trial?.explanation}
      </p>
      <div className={styles.acts}>
        <Button busy={!memory || save.isPending} onClick={() => decide("active")}>
          Use it from now on
        </Button>
        <Button busy={!memory || save.isPending} onClick={() => decide("retired")}>
          Leave it out
        </Button>
        <Link to="/learning" search={{ part: "lessons" }}>
          See how it was tried
        </Link>
      </div>
      {save.error && <Problem error={save.error} />}
    </>
  );
}
