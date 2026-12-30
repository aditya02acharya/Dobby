import { useQuery } from "@tanstack/react-query";
import type { CodeChanges, Member, ProjectText } from "./contract";
import { ApiError, api, apiPath } from "./http";
import { keys } from "./keys";

// What a repaired program or project is made of, and what was changed in it.

const base = (job: string, deliverable: string, version: number) => ["jobs", job, "deliverables", deliverable, "versions", version] as const;

const ASK_AGAIN = 2_000;
const MOST_TRIES = 60;

/** The comparison is made after a version is saved. Until it is there the server says so, and this asks again. */
export function useCodeChanges(job: string, deliverable: string, version: number) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable, version), "changes"],
    queryFn: ({ signal }) => api.get<CodeChanges>([...base(job, deliverable, version), "changes"], { signal }),
    retry: (failures, error) => error instanceof ApiError && error.code === "not_ready" && failures < MOST_TRIES,
    retryDelay: ASK_AGAIN,
  });
}

/** The same as a file for `git apply`. */
export function patchUrl(job: string, deliverable: string, version: number): string {
  return apiPath([...base(job, deliverable, version), "changes.patch"]);
}

/** The files in a project. */
export function useProjectFiles(job: string, deliverable: string, version: number, enabled: boolean) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable, version), "files"],
    queryFn: ({ signal }) => api.get<Member[]>([...base(job, deliverable, version), "files"], { signal }),
    enabled,
  });
}

export function useProjectText(job: string, deliverable: string, version: number, path: string | undefined) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable, version), "files", path],
    queryFn: ({ signal }) => api.get<ProjectText>([...base(job, deliverable, version), "files", ...(path ?? "").split("/")], { signal }),
    enabled: path !== undefined,
  });
}

/** One question, card or note of a page for learners. */
export interface PageItem {
  id: string;
  kind: "choice" | "number" | "text" | "card" | "note";
  ask?: string;
  options?: string[];
  answer?: string[];
  tolerance?: number;
  unit?: string;
  explain?: string;
  claims?: string[];
  text?: string;
}

export interface PageContent {
  title: string;
  for: string;
  items: PageItem[];
}

/** What a page asks and answers, as text. Null for a page that has no such list. */
export function usePageContent(job: string, deliverable: string, version: number, enabled: boolean) {
  return useQuery({
    queryKey: [...keys.content(job, deliverable, version), "content-block"],
    queryFn: async ({ signal }) => {
      try {
        return await api.get<PageContent>([...base(job, deliverable, version), "content-block"], { signal });
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
    enabled,
  });
}
