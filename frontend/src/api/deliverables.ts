import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Deliverable, DeliverableContent, FileInfo, PassageLock, VersionCreate, VersionDiff } from "./contract";
import { ApiError, api, apiPath, fetchFile } from "./http";
import { keys } from "./keys";

export const base = (job: string, deliverable: string, version: number) =>
  ["jobs", job, "deliverables", deliverable, "versions", version] as const;

/**
 * Text, claim marks and sheets of one version. Version 0 means that nothing is written yet. `follow`
 * keeps the version before on the page until the next one has come, so that the place of whoever is
 * reading it is not lost. `isPlaceholderData` is then true.
 */
export function useDeliverableContent(job: string, deliverable: string | undefined, version: number, follow = false) {
  return useQuery({
    queryKey: keys.content(job, deliverable ?? "", version),
    queryFn: ({ signal }) => api.get<DeliverableContent>(base(job, deliverable ?? "", version), { signal }),
    enabled: deliverable !== undefined && version > 0,
    ...(follow && { placeholderData: keepPreviousData<DeliverableContent> }),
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
  // A browser takes ".." as the folder above, which would lead to another part of the API.
  const parts = name.split("/").filter((part) => part !== "." && part !== "..");
  return apiPath([...base(job, deliverable, version), "pictures", ...parts]);
}

/** Address of a website deliverable, for an `<iframe sandbox="allow-scripts allow-forms allow-modals">`. */
export function siteUrl(job: string, deliverable: string, version: number, path = "index.html"): string {
  return apiPath([...base(job, deliverable, version), "site", ...path.split("/")]);
}

/** Whether a zip has a page to open. One with a program in it, or a set of files, has none. */
export function useHasSite(job: string, deliverable: string, version: number, enabled: boolean) {
  return useQuery({
    enabled,
    queryKey: [...keys.content(job, deliverable, version), "site"],
    queryFn: async () => {
      try {
        await fetchFile(siteUrl(job, deliverable, version, ""));
        return true;
      } catch (error) {
        if (error instanceof ApiError && error.status >= 400 && error.status < 500 && error.status !== 401) return false;
        throw error;
      }
    },
  });
}

/** The addresses outside that stand in the pages of a site. Nothing else is opened for it. */
export function useSiteLinks(job: string, deliverable: string, version: number) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable, version), "links"],
    queryFn: ({ signal }) => api.get<string[]>([...base(job, deliverable, version), "links"], { signal }),
  });
}

const ASK_AGAIN = 3_000;
const MOST_TRIES = 60;

/**
 * Fetches a file to save. A PDF is only made when somebody asks for it, and the server says so until
 * it is there. `failureCount` then tells that this is still waiting.
 */
export function useDownload() {
  return useMutation({
    mutationFn: fetchFile,
    retry: (failures, error) => error instanceof ApiError && error.code === "not_ready" && failures < MOST_TRIES,
    retryDelay: ASK_AGAIN,
  });
}

export function downloadUrl(job: string, deliverable: string, version: number, format?: string): string {
  return apiPath([...base(job, deliverable, version), "download"], { format });
}

/** Makes a file of a result, to start another job from. */
export function useTakeResult() {
  return useMutation({
    mutationFn: (wanted: { job_id: string; deliverable_id: string; version: number }) => api.post<FileInfo>(["files", "from-result"], wanted),
  });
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

/** Keeps words of the current version as they stand. Nothing is asked of the job, so a finished one stays finished. */
export function useSettlePassage(job: string, deliverable: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (passage: PassageLock) => api.post<Deliverable>(["jobs", job, "deliverables", deliverable, "locks"], passage),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.job(job) }),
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
