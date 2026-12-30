import type { Material, MaterialChange, MaterialIn } from "./contract";
import { api } from "./http";
import { useJobChange } from "./jobs";

/** Adds to a job that is under way. One that has ended takes material with a revision. */
export function useAddMaterial(job: string) {
  return useJobChange(job, (materials: MaterialIn[]) => api.post<Material[]>(["jobs", job, "materials"], materials));
}

export function useChangeMaterial(job: string) {
  return useJobChange(job, ({ letter, ...change }: MaterialChange & { letter: string }) =>
    api.patch<Material>(["jobs", job, "materials", letter], change),
  );
}
