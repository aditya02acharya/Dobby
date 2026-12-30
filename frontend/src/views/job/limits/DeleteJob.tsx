import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { afterwards } from "@/api/afterwards";
import { useDeleteJob } from "@/api/jobs";
import { TextButton } from "@/components/Button";
import { Confirm } from "@/components/Dialog";
import { useProof } from "../proof";

export function DeleteJob() {
  const { job, ended } = useProof();
  const navigate = useNavigate();
  const remove = useDeleteJob();
  const [asking, setAsking] = useState(false);
  return (
    <>
      <TextButton onClick={() => setAsking(true)}>Delete this job</TextButton>
      <Confirm
        open={asking}
        onClose={() => setAsking(false)}
        title={`Delete “${job.title}”?`}
        action="Delete this job and its files"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => afterwards(remove.mutateAsync(job.id), () => void navigate({ to: ended ? "/archive" : "/" }))}
      >
        <p>
          {!ended && "Dobby stops working on it. "}
          Everything it wrote, its evidence and its record are gone for everyone, and cannot be brought back. What already left Dobby, such as an email, is not undone.
        </p>
      </Confirm>
    </>
  );
}
