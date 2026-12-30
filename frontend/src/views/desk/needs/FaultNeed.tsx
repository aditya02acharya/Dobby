import { afterwards } from "@/api/afterwards";
import { useSendCommand } from "@/api/commands";
import { Button } from "@/components/Button";
import { Problem } from "@/components/Said";
import type { NeedProps } from "./Needs";
import styles from "./Needs.module.css";

/** Dobby gave up on a job after the same fault again and again. */
export function FaultNeed({ item, onSettled }: NeedProps) {
  const send = useSendCommand(item.job_id ?? "");
  const tell = (kind: "resume" | "cancel", words: string) => afterwards(send.mutateAsync({ kind, text: "" }), () => onSettled(words));
  return (
    <>
      {item.detail && <p>{item.detail}</p>}
      <div className={styles.acts}>
        <Button busy={send.isPending} onClick={() => tell("resume", "Dobby tries again.")}>
          Try again
        </Button>
        <Button busy={send.isPending} onClick={() => tell("cancel", "Stopped. What there is stays with the job.")}>
          Stop it
        </Button>
      </div>
      {send.error && <Problem error={send.error} />}
    </>
  );
}
