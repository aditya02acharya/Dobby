import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Deliverable, DeliverableContent, VersionCreate, VersionDiff } from "./contract";
import { api, apiPath } from "./http";
import { keys } from "./keys";

const base = (job: string, deliverable: string, version: number) =>
  ["jobs", job, "deliverables", deliverable, "versions", version] as const;

/** Text, claim marks and sheets of one version. Version 0 means that nothing is written yet. */
export function useDeliverableContent(job: string, deliverable: string | undefined, version: number) {
  return useQuery({
    queryKey: keys.content(job, deliverable ?? "", version),
    queryFn: ({ signal }) => api.get<DeliverableContent>(base(job, deliverable ?? "", version), { signal }),
    enabled: deliverable !== undefined && version > 0,
  });
}

/** How one version differs from an earlier one, for "Changes since version 4". */
export function useVersionDiff(job: string, deliverable: string | undefined, version: number, before: number | undefined) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable ?? "", version), "diff", before],
    queryFn: ({ signal }) =>
      api.get<VersionDiff>([...base(job, deliverable ?? "", version), "diff"], { query: { before }, signal }),
    enabled: deliverable !== undefined && before !== undefined && version > 0,
  });
}

/** Address of a rendered page, for an `<img>`. Pages count from 1. */
export function pageUrl(job: string, deliverable: string, version: number, page: number): string {
  return apiPath([...base(job, deliverable, version), "pages", page]);
}

/** Address of a picture that the text of a version shows, by the name it uses. */
export function pictureUrl(job: string, deliverable: string, version: number, name: string): string {
  return apiPath([...base(job, deliverable, version), "pictures", ...name.split("/")]);
}

/** Address of a website deliverable, for an `<iframe sandbox="allow-scripts">`. */
export function siteUrl(job: string, deliverable: string, version: number, path = "index.html"): string {
  return apiPath([...base(job, deliverable, version), "site", ...path.split("/")]);
}

/** Whether a zip has a page to open. One with a program in it, or a set of files, has none. */
export function useHasSite(job: string, deliverable: string, version: number) {
  return useQuery({
    queryKey: ["jobs", job, "deliverables", deliverable, "versions", version, "site"],
    queryFn: async ({ signal }) => (await fetch(siteUrl(job, deliverable, version, ""), { signal })).ok,
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export function downloadUrl(job: string, deliverable: string, version: number, format?: string): string {
  return apiPath([...base(job, deliverable, version), "download"], { format });
}

/** Saves the person's own edit as a new version. A 409 means that a newer version exists. */
export function useSaveVersion(job: string, deliverable: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: VersionCreate) =>
      api.post<Deliverable>(["jobs", job, "deliverables", deliverable, "versions"], version),
    onSettled: () => client.invalidateQueries({ queryKey: keys.job(job) }),
  });
}

/** Lets Dobby edit a passage again. */
export function useUnlockPassage(job: string, deliverable: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (lock: string) => api.delete<Deliverable>(["jobs", job, "deliverables", deliverable, "locks", lock]),
    onSettled: () => client.invalidateQueries({ queryKey: keys.job(job) }),
  });
}
