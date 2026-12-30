import { useState } from "react";
import { useDesk } from "@/api/desk";
import { TextButton } from "@/components/Button";
import { Needs } from "@/views/desk/needs/Needs";
import { useProof } from "./proof";

/** Above the work: the one thing somebody has to decide, as it stands on the desk. */
export function JobNeeds() {
  const { job } = useProof();
  const [all, setAll] = useState(false);
  const items = (useDesk().data?.attention ?? []).filter((item) => item.job_id === job.id && item.kind !== "lesson");
  const rest = items.length - 1;
  return (
    <>
      <Needs items={all ? items : items.slice(0, 1)} jobs={[]} here />
      {rest > 0 && !all && (
        <p>
          <TextButton onClick={() => setAll(true)}>{`${rest} more to decide`}</TextButton>
        </p>
      )}
    </>
  );
}
