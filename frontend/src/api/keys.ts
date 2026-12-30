import type { JobStatus } from "./contract";

export interface JobFilter {
  /** One status, or several of which any will do. */
  status?: JobStatus | readonly JobStatus[] | undefined;
  q?: string | undefined;
  standing?: string | undefined;
}

/**
 * Query keys. Everything about one job starts with `["job", id]`, so one event about the job
 * refreshes all of it.
 */
export const keys = {
  session: ["session"],
  desk: ["desk"],
  jobs: ["jobs"],
  jobList: (filter: JobFilter) => ["jobs", filter],
  job: (id: string) => ["job", id],
  jobDetail: (id: string) => ["job", id, "detail"],
  trace: (id: string) => ["job", id, "trace"],
  why: (id: string, ref: string) => ["job", id, "why", ref],
  // Versions and sources never change once stored, so they are kept outside the job's key.
  content: (job: string, deliverable: string, version: number) => ["content", job, deliverable, version],
  source: (job: string, source: string) => ["source", job, source],
  standing: ["standing"],
  presets: ["presets"],
  gateways: ["gateways"],
  models: ["models"],
  modelList: (q: string, gateway: string) => ["models", { q, gateway }],
  settings: ["settings"],
  people: ["people"],
  connections: ["connections"],
  memory: ["memory"],
  learning: ["learning"],
  prompts: ["prompts"],
  promptTrials: ["prompts", "trials"],
  system: ["system"],
} as const;
