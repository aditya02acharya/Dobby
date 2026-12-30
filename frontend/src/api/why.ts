import { useQuery } from "@tanstack/react-query";
import type { Why } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

/** Why something in a job is as it is, from its records: "c12" a statement, "l5" a line, "e417" a moment. */
export function useWhy(job: string, ref: string | undefined) {
  return useQuery({
    queryKey: keys.why(job, ref ?? ""),
    queryFn: ({ signal }) => api.get<Why>(["jobs", job, "why", ref ?? ""], { signal }),
    enabled: ref !== undefined,
  });
}
