import { useMutation, useQuery } from "@tanstack/react-query";
import type { Desk } from "./contract";
import { api } from "./http";
import { keys } from "./keys";

export function useDesk() {
  return useQuery({ queryKey: keys.desk, queryFn: ({ signal }) => api.get<Desk>(["desk"], { signal }) });
}

/** What had ended by `at`, when the desk was read, is no longer new. The page keeps what it shows until it is read again. */
export function useMarkDeskSeen() {
  return useMutation({
    mutationFn: (at: string) => api.post<Desk>(["desk", "seen"], undefined, { query: { at } }),
  });
}
