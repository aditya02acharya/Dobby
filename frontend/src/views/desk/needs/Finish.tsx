import { afterwards } from "@/api/afterwards";
import { useSendCommand } from "@/api/commands";
import { TextButton } from "@/components/Button";
import { Problem } from "@/components/Said";
import type { NeedProps } from "./Needs";

/** The way out of any wait: it checks what exists, and says what is missing. */
export function Finish({ job, disabled = false, words = "Finish with what it has", onSettled }: { job: string; disabled?: boolean; words?: string; onSettled: NeedProps["onSettled"] }) {
  const finish = useSendCommand(job);
  return (
    <>
      <TextButton
        disabled={disabled || finish.isPending}
        onClick={() => afterwards(finish.mutateAsync({ kind: "finish", text: "" }), () => onSettled("It finishes with what it has, and says what is missing."))}
      >
        {words}
      </TextButton>
      {finish.error && <Problem error={finish.error} />}
    </>
  );
}
