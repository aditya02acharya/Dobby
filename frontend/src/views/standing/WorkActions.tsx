import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import type { StandingWork } from "@/api/contract";
import { useDeleteStanding, useRunStanding, useSaveStanding } from "@/api/standing";
import { Button, TextButton } from "@/components/Button";
import { Confirm } from "@/components/Dialog";
import { Problem, Said } from "@/components/Said";
import { writeOf } from "@/lib/standing";
import styles from "./WorkSheet.module.css";

/** Things that happen at once, apart from the terms that are edited and saved. */
export function WorkActions({ work }: { work: StandingWork }) {
  const navigate = useNavigate();
  const run = useRunStanding();
  const save = useSaveStanding();
  const remove = useDeleteStanding();
  const [removing, setRemoving] = useState(false);
  const [before, setBefore] = useState<string | null>(null);
  const latest = run.data?.last_job_id;
  return (
    <div>
      <div className={styles.acts}>
        <Button busy={run.isPending} onClick={() => {
            setBefore(work.last_job_id);
            run.mutate(work.id);
          }}>
          Run it now
        </Button>
        <Button busy={save.isPending} onClick={() => save.mutate({ id: work.id, work: { ...writeOf(work), active: !work.active } })}>
          {work.active ? "Turn it off" : "Turn it on again"}
        </Button>
        <TextButton onClick={() => setRemoving(true)}>Delete it</TextButton>
      </div>
      {run.isSuccess && (
        <Said>
          {latest && latest !== before ? (
            <>
              It has started.{" "}
              <Link to="/jobs/$id" params={{ id: latest }}>
                Open this run
              </Link>
            </>
          ) : (
            "The last run was still waiting. It now finishes with what it has, and then the new one starts."
          )}
        </Said>
      )}
      {(run.error ?? save.error) && <Problem error={(run.error ?? save.error)!} />}
      <Confirm
        open={removing}
        onClose={() => setRemoving(false)}
        title={`Delete “${work.title}”?`}
        action="Delete this standing work"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => afterwards(remove.mutateAsync(work.id), () => void navigate({ to: "/standing" }))}
      >
        <p>It will not run again. The jobs it has already done stay in your past jobs.</p>
      </Confirm>
    </div>
  );
}
