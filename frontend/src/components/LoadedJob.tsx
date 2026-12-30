import type { ReactNode } from "react";
import { ApiError } from "@/api/http";
import type { JobDetail } from "@/api/contract";
import { useJob } from "@/api/jobs";
import { NotFound } from "@/app/RouteProblem";
import { Loaded } from "./Loaded";
import { Page } from "./Page";

/** For the views of one job, which fill the window: until there is a job, an ordinary page says why. */
export function LoadedJob({ id, reading, children }: { id: string; reading: string; children: (job: JobDetail) => ReactNode }) {
  const job = useJob(id);
  if (job.data !== undefined) return children(job.data);
  if (job.error instanceof ApiError && job.error.status === 404) return <NotFound />;
  return (
    <Page>
      <Loaded query={job} reading={reading}>
        {children}
      </Loaded>
    </Page>
  );
}
